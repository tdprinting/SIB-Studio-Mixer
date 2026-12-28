// SIB offline mix kernels. No audio callback, allocations or persistent filter state.
// Build with tools/build_render_kernels.py. Inputs are interleaved mono/stereo float32.
#include <algorithm>
#include <cmath>
#include <cstdint>
#if defined(__SSE2__) || defined(_M_X64)
#include <emmintrin.h>
#define SIB_SSE 1
#endif
#if defined(_WIN32)
#define API extern "C" __declspec(dllexport)
#else
#define API extern "C" __attribute__((visibility("default")))
#endif

namespace {
struct FloatMode {
#ifdef SIB_SSE
    // Avoid slow subnormal tails during rests. Restore the caller's FP mode.
    unsigned saved = _mm_getcsr();
    FloatMode() { _mm_setcsr(saved | 0x8040); }
    ~FloatMode() { _mm_setcsr(saved); }
#endif
};

template<int C>
void filter(const float* x, float* y, int n, const double* sos, int stages) {
    // Same transposed direct-form II as scipy.signal.sosfilt, with double
    // intermediates between sections. Work in L1-sized tiles.
    constexpr int B = 1024;
    double z[16][C][2] = {};
    alignas(32) double block[C*B];
    for (int start=0; start<n; start+=B) {
        const int count = std::min(n-start, B);
        for (int i=0; i<C*count; ++i) block[i] = x[C*start+i];
        for (int s=0; s<stages; ++s) {
            const double* h = sos+6*s;
#ifdef SIB_SSE
            if constexpr (C==2) {
                // One stereo frame per vector. Preserve the same order of
                // double operations as the mono path, including across tiles.
                __m128d a=_mm_set_pd(z[s][1][0], z[s][0][0]);
                __m128d b=_mm_set_pd(z[s][1][1], z[s][0][1]);
                const auto h0=_mm_set1_pd(h[0]), h1=_mm_set1_pd(h[1]), h2=_mm_set1_pd(h[2]);
                const auto h4=_mm_set1_pd(h[4]), h5=_mm_set1_pd(h[5]);
                for (int i=0; i<count*2; i+=2) {
                    const auto u=_mm_load_pd(block+i);
                    const auto v=_mm_add_pd(_mm_mul_pd(h0,u),a);
                    a=_mm_add_pd(_mm_sub_pd(_mm_mul_pd(h1,u),_mm_mul_pd(h4,v)),b);
                    b=_mm_sub_pd(_mm_mul_pd(h2,u),_mm_mul_pd(h5,v));
                    _mm_store_pd(block+i,v);
                }
                _mm_storeu_pd(z[s][0],_mm_unpacklo_pd(a,b));
                _mm_storeu_pd(z[s][1],_mm_unpackhi_pd(a,b));
                continue;
            }
#endif
            for (int c=0; c<C; ++c) {
                double a=z[s][c][0], b=z[s][c][1];
                for (int i=c; i<count*C; i+=C) {
                    double u=block[i];
                    double v=h[0]*u+a;
                    a=h[1]*u-h[4]*v+b;
                    b=h[2]*u-h[5]*v;
                    block[i]=v;
                }
                z[s][c][0]=std::abs(a)<1e-150 ? 0 : a;
                z[s][c][1]=std::abs(b)<1e-150 ? 0 : b;
            }
        }
        for (int i=0; i<C*count; ++i) y[C*start+i]=static_cast<float>(block[i]);
    }
}

inline double shape(double x, int kind, double drive, double gain) {
    x *= drive;
    if (kind==2) {
        x /= gain;
        if (std::abs(x)>.5)
            x = std::copysign(.5+.5*std::tanh(2*(std::abs(x)-.5)),x);
        return x*gain;
    }
    if (kind==1 && x<0) return std::tanh(.7*x)/.7*.9/gain;
    return std::tanh(x)/gain;
}

// The same 20*factor+1 Kaiser-windowed sinc taps as resample_poly. Split by
// phase so the intermediate 2x/4x buffer fits in cache. No quality switch.
template<int F>
void nonlinear(const float* x, float* y, int n, int ch, const double* h,
               int kind, double drive, double gain) {
    constexpr int B=1024;
    alignas(32) float samples[B+40], interp[B+20];
    alignas(32) double shaped[B+20], acc[B];
    for (int c=0; c<ch; ++c) {
        for (int start=0; start<n; start+=B) {
            int count=std::min(n-start,B);
            for (int j=0; j<count+40; ++j) {
                int t=start+j-20;
                samples[j]=t>=0 && t<n ? x[t*ch+c] : 0;
            }
            std::fill(acc,acc+count,0.);
            for (int phase=0; phase<F; ++phase) {
                std::fill(interp,interp+count+20,0.f);
                for (int k=(phase ? 1 : 0); k<=20; ++k) {
                    float coef=static_cast<float>(h[(20-k)*F+phase])*F;
                    for (int j=0; j<count+20; ++j)
                        interp[j]+=samples[j+k]*coef;
                }
                for (int j=0; j<count+20; ++j) {
                    int t=start+j-10;
                    shaped[j]=t>=0 && t<n ? shape(interp[j],kind,drive,gain) : 0.;
                }
                for (int k=0; k<=(phase ? 19 : 20); ++k) {
                    double coef=h[(20-k)*F-phase];
                    for (int j=0; j<count; ++j) acc[j]+=shaped[j+k]*coef;
                }
            }
            for (int j=0;j<count;++j) y[(start+j)*ch+c]=static_cast<float>(acc[j]);
        }
    }
}
}

API int sib_mix_version() { return 1; }
API void sib_filter(const float* x, float* y, int n, int ch, const double* h, int stages) {
    if (stages<1 || stages>16) return;
    FloatMode mode;
    if (ch==2) filter<2>(x,y,n,h,stages);
    else if (ch==1) filter<1>(x,y,n,h,stages);
}
API void sib_shape(const float* x, float* y, int n, int ch, const double* h,
                   int kind, double drive, double gain) {
    FloatMode mode;
    if (kind==2) nonlinear<4>(x,y,n,ch,h,kind,drive,gain);
    else nonlinear<2>(x,y,n,ch,h,kind,drive,gain);
}
