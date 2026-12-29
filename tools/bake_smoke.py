"""Bake a six-second loop of booth fog. Run from the repo root with NumPy, SciPy and Pillow.

Only the density travels with the desktop app. Qt lights it in two planes, so
the moving artists and chrome microphone can sit inside the haze. No solver,
video player, network connection or OpenGL context is needed during startup.
"""
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.fft import fftfreq, irfft2, rfft2, rfftfreq
from scipy.ndimage import gaussian_filter, map_coordinates


FPS, SECONDS, LAP = 24, 6, 2
W, H = 640, 360
Y, X = np.indices((H, W), dtype="f")
WINDOW = np.s_[48:312, 64:576]
DT = 1 / FPS
FX, FY = rfftfreq(W).astype("f"), fftfreq(H).astype("f")[:, None]
K2 = FX**2 + FY**2
K2[0, 0] = 1.
ROOM = Path("assets/brand/booth")


def project(u, v):
    """Remove divergence. The periodic part of the domain stays outside the artwork."""
    a, b = rfft2(u), rfft2(v)
    radial = (FX*a+FY*b)/K2
    return irfft2(a-FX*radial), irfft2(b-FY*radial)


def turbulence(rng, size):
    a = rng.standard_normal((H, W), dtype="f")
    # The curl of a stream function has no sources or sinks.
    psi = gaussian_filter(a, size, mode="wrap")
    dy, dx = np.gradient(psi)
    scale = np.std(dx)
    return dy/scale, -dx/scale


def sample(a, coords):
    return map_coordinates(a, coords, order=1, mode="grid-wrap")


def simulate(*, wisps=False):
    rng = np.random.default_rng(2591 if wisps else 792)
    density = np.zeros_like(X)
    u, v = np.full_like(X, 7.), np.full_like(Y, -18.)
    currents = []
    for size, strength, period in ((28, 14, 15.), (12, 7, 8.), (5, 3, 4.7)):
        a, b = turbulence(rng, size)
        c, d = turbulence(rng, size)
        u += a*strength
        v += b*strength
        currents.append((strength*a, strength*b, strength*c, strength*d, period))
    # Warm rising streams, plus thinner, oblique wisps from just outside the frame.
    # Vary the sources independently so the smoke never moves as one sheet.
    jets = (
        (35, 203, 11, 5, 68, -12), (38, 276, 22, 10, 42, -12),
        (90, 304, 14, 6, 24, -39), (143, 276, 5, 4, 29, -32),
        (195, 299, 23, 8, 30, -13), (242, 290, 8, 3, 18, -43),
        (289, 293, 12, 4, -21, -36), (347, 300, 6, 4, 29, -43),
        (408, 283, 8, 4, -13, -39), (468, 312, 21, 8, -23, -20),
        (522, 287, 6, 3, -32, -34), (588, 239, 10, 6, -62, -6),
        (601, 159, 9, 4, -55, -9))
    if wisps:
        # Transverse eddies shed much thinner trails over the broader rising plumes.
        jets = tuple((int(i), 268+int(16*np.cos(i)), 3, 2, -33 if i > 284 else 39, -55)
                     for i in np.linspace(69, 585, 18))
    # Let old smoke leave through the ceiling before the periodic boundary.
    decay = np.exp(-DT*(.215+5*np.clip((47-Y)/42, 0, 1)))
    warm = 8*FPS
    for step in range(-warm, FPS*(SECONDS+LAP)):
        t = step*DT
        # Midpoint backtrace: a wisp travels around a vortex instead of cutting across it.
        half = np.array([Y-v*(DT/2), X-u*(DT/2)])
        dy, dx = DT*sample(v, half), DT*sample(u, half)
        trace = np.array([Y-dy, X-dx])
        u, v = sample(u, trace), sample(v, trace)
        cloud = sample(density, trace)
        # Compensate for interpolation loss on fine filaments, with some real diffusion.
        cloud += .41*(density-sample(cloud, [Y+dy, X+dx]))
        density = np.clip(cloud, 0, 3)*decay
        u += .30*DT*(7.-u)
        v += .30*DT*(-18.-v) - 11*DT*density
        for a, b, c, d, period in currents:
            phase = t*2*np.pi/period
            ca, sa = np.float32(.54*DT*np.cos(phase)), np.float32(.54*DT*np.sin(phase))
            u += ca*a + sa*c
            v += ca*b + sa*d
        # Keep tight curls alive at the edge of rolling billows.
        curl = np.gradient(v, axis=1)-np.gradient(u, axis=0)
        ny, nx = np.gradient(np.abs(curl))
        force = (3.95 if wisps else .85)*DT*curl/np.sqrt(nx*nx+ny*ny+1.e-4)
        u += force*ny
        v -= force*nx
        for i, (cx, cy, rx, ry, vx, vy) in enumerate(jets):
            region = np.s_[cy-24:cy+24, max(0, cx-60):cx+60]
            angle = t*(1.16+.18*(i % 4))+i*2.47
            x = X[region] - (cx+9*np.sin(angle))
            y = Y[region] - (cy+5*np.cos(angle*1.63))
            source = np.exp(-((x/rx)**2+(y/ry)**2)).astype("f")
            puff = np.float32(.54+.34*np.sin(angle*1.93)+.12*np.cos(angle*3.1))
            density[region] += 5.5*DT*source*puff
            u[region] += DT*4*source*(vx-u[region])
            v[region] += DT*4*source*(vy-v[region])
        u, v = project(u, v)
        if step >= 0:
            # Scattering close to a strand and a broader, out-of-focus halo.
            body = gaussian_filter(density, 1.25)
            halo = gaussian_filter(density, 7.5)
            yield (.60*density+.26*body+.14*halo)[WINDOW].copy()


def loop(*, wisps=False):
    frames = np.stack(list(simulate(wisps=wisps)))
    n = FPS*LAP
    fade = (.5-.5*np.cos(np.arange(n, dtype="f")*np.pi/n))[:, None, None]
    frames[-n:] += (frames[:n]-frames[-n:])*fade
    return frames[n:]


def atlas(frames, cols):
    return np.vstack([np.hstack(row) for row in np.split(frames, len(frames)//cols)])


def scatter(frames, wisps):
    """Project layers of translucent vapor with progressively finer turbulence."""
    n, h, w = frames.shape
    y, x = np.indices((h, w), dtype="f")
    rng = np.random.default_rng(97)
    # Sub-grid detail rises with the smoke and evolves continuously over the loop.
    fields = []
    for size in (39, 17, 8, 4, 2):
        grid = rng.standard_normal((3, round(h/size), round(w/size)), dtype="f")
        fields.append(np.array([map_coordinates(g, [y*g.shape[0]/h, x*g.shape[1]/w],
                                                 mode="grid-wrap", order=3) for g in grid]))

    def refract(i, channel):
        a = np.zeros_like(x)
        for j, noise in enumerate(fields):
            t = i*2*np.pi/n
            phase = t*(1+j//2)
            ang = np.float32(np.cos(phase))
            rot = np.float32(np.sin(phase))
            values = noise[channel]*ang + noise[(channel+1)%3]*rot
            a += (.53**j)*sample(values, [y+np.float32(h*i/n), x+np.float32(15*np.sin(t))])
        return a

    for i in range(n):
        a, b, c = (refract(i, k) for k in range(3))
        primary = map_coordinates(frames[i], [y+3.2*a, x+3.7*b], order=1, mode="reflect")
        fine = map_coordinates(wisps[i], [y-16+1.1*b, x+1.4*c], order=1, mode="reflect")
        body = gaussian_filter(frames[i], 11.)
        # Different depths share the lighting but keep their own billows and speed.
        middle = map_coordinates(wisps[(i+55)%n], [y+9+3.1*c, (w-1-x)+3.8*a], order=1, mode="reflect")
        vapor = .29*primary+.22*body+1.62*fine+.56*middle
        vapor *= np.clip(1.+.18*c+.08*a, .12, 2.25)
        # Soft forward scattering along the edges of thin, backlit filaments.
        edge = abs(gaussian_filter(vapor, .9)-gaussian_filter(vapor, 3.1))
        depth = .90*vapor + .64*edge + .21*gaussian_filter(vapor, 7.)
        yield (255*(1-np.exp(-2.05*depth))).round().astype("uint8")


def bake(frames, wisps):
    alpha = np.stack(list(scatter(frames, wisps)))
    Image.fromarray(atlas(alpha, 12)).save(ROOM/"smoke.jpg", quality=92, optimize=True)
    # The compact colour pass can run slower behind the transport or on the phone.
    small = np.array([np.asarray(Image.fromarray(a).resize((256, 132), Image.Resampling.LANCZOS))
                      for a in alpha[::2]])
    x = np.linspace(0., 1., 256)
    colors = np.array([[241, 48, 67], [255, 115, 121], [209, 204, 236], [97, 165, 255], [25, 95, 248]])
    tint = np.stack([np.interp(x, [0, .29, .5, .71, 1], c) for c in colors.T], axis=-1).astype("f")
    fade = np.interp(np.arange(132), [0, 38, 57, 107, 131], [.72, .28, .7, 1., 0.]).astype("f")
    rgb = (small[..., None]*(tint/255.)*fade[:, None, None]).round().astype("uint8")
    Image.fromarray(atlas(rgb, 9)).save(ROOM/"haze.webp", quality=85, method=6)


if __name__ == "__main__":
    bake(loop(), loop(wisps=True))
