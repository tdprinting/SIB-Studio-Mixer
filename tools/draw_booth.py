"""Rebuild the original booth illustrations. Requires PySide6, numpy, scipy and Pillow.

Run `python tools/draw_booth.py` from the repository root. The desktop and
phone builds ship the images directly and don't need the art tools.
"""
from pathlib import Path
import sys
import numpy as np
from scipy.ndimage import map_coordinates, gaussian_filter
from PySide6.QtGui import QPainter, QImage
from PySide6.QtSvg import QSvgRenderer
from PIL import Image, ImageDraw

root=Path("mobile")
dev=Path("build/phone/qa")
brand=Path("assets/brand/booth")
random=np.random.default_rng(28284)
F=np.float32
W,H=1440,744
y,x=np.indices((H,W),dtype=F)/1.2


def cloud(dx,dy,xx=x,yy=y):
    v=random.normal(0,1,(round(680/dy)+4,round(1250/dx)+4)).astype(F)
    return map_coordinates(v,[yy/dy+1,xx/dx+1],mode="reflect",order=3)


def wash(cx,cy,sx,sy):
    return np.exp(-(((x-cx)/sx)**2+((y-cy)/sy)**2))


def tint(t,c):
    return t[:,:,None]*np.array(c,dtype=F)


def cl(t):
    return np.clip(t,0,1)


def make_atmosphere():
    # Advect a series of graphite washes in the same curl field.
    a=x+81*cloud(192,126)+28*cloud(76,64)+6*cloud(25,14)
    b=y+36*cloud(148,102)+14*cloud(68,55)+6*cloud(27,32)
    drift=cloud(200,200,a,b)*.17+cloud(94,74,a,b)*.19+cloud(71,39,a,b)*.08
    a+=33*cloud(112,104,a,b)+6*cloud(38,32,a,b)
    b+=19*cloud(148,96,a,b)+4*cloud(41,27,a,b)
    smoke=cl(.65+drift+.055*cloud(25,18,a,b)+.033*cloud(13,9,a,b)+.019*cloud(5,3))
    smoke+=.3*np.exp(-np.abs(cloud(90,47,a,b)) *4)
    smoke=gaussian_filter(smoke,.85)
    # Rectangular studio panels, distant lamps and diffused edge light.
    base=tint(np.ones_like(x),(5,6,10))
    base+=tint(wash(590,245,408,228)*(.68+smoke*.54),(35,41,50))
    for cx,c in [(310,(236,26,28)),(905,(11,93,239))]:
        base+=tint((wash(cx,238,238,195)+.33*wash(cx,314,350,232))*(.16+.84*smoke),c)
        base+=tint((wash(cx,203,150,142)+.35*wash(cx,234,206,108))*smoke**2,(87,96,91))
        s=1 if cx<600 else -1
        for i in range(4):
            dx=cx-s*(168+i*34)
            band=wash(dx,207,9,222)
            base+=tint(band*.11,c)
    base+=tint((.35+smoke)**2*wash(594,230,63,168),(31,34,43))
    # little rays of light raking through the booth
    for flip,c in [(False,(255,81,58)),(True,(87,164,255))]:
        u=x if not flip else 1200-x
        v=u*.67+y
        base+=tint(np.exp(-((v-385)/97)**2)*wash(600,20,410,278)*smoke*.165,c)
        base+=tint(np.exp(-((v-415)/13)**2)*wash(600,20,310,268)*smoke*.11,c)
    return base


def illustration(paths):
    src=f'<svg width="1200" height="620" viewBox="0 0 1200 620" xmlns="http://www.w3.org/2000/svg"><defs>{defs}</defs>{paths}</svg>'
    target=QImage(W,H,QImage.Format_RGBA8888)
    target.fill(0)
    draw=QPainter(target)
    QSvgRenderer(src.encode()).render(draw)
    draw.end()
    return np.frombuffer(target.bits(),np.uint8).reshape(H,W,4).astype(F)


def grad(name,colors,axis='x'):
    direction='x1="0%" x2="100%"' if axis=='x' else 'x1="0%" x2="0%" y1="0%" y2="100%"'
    return f'<linearGradient id="{name}" {direction}>'+''.join(
      f'<stop offset="{i}%" stop-color="#{color}"/>' for i,color in colors)+'</linearGradient>'


defs=grad('cloth',[(0,'180b0f'),(13,'2a1118'),(28,'10080f'),(52,'050509'),(80,'0b080d'),(92,'1c080e'),(100,'5f1518')])
defs+=grad('steel',[(0,'f4574e'),(5,'531e26'),(12,'0c0a13'),(19,'27212e'),(32,'b19492'),(44,'423f43'),(60,'11131e'),(79,'282f45'),(90,'080c16'),(100,'669cf0')])
defs+=grad('mesh',[(0,'fb706d'),(7,'b64a46'),(20,'75474a'),(31,'cab0a6'),(52,'615f64'),(78,'171e30'),(96,'435579'),(100,'86baff')])
defs+=grad('head',[(0,'c23636'),(6,'1d0f17'),(12,'431721'),(25,'130d12'),(43,'4d181f'),(65,'180911'),(90,'0c090e'),(100,'732127')])
defs+=grad('hood',[(0,'7c1d21'),(7,'250f18'),(19,'170c13'),(48,'060409'),(82,'080508'),(96,'271016'),(100,'ee3d39')])


def path(d,fill="#040407",attr=""):
    return f'<path d="{d}" fill="{fill}" {attr}/>'


def line(d,c,w=2,alpha=1):
    return path(d,"none",f'stroke="{c}" stroke-width="{w}" opacity="{alpha}" stroke-linecap="round" stroke-linejoin="round"')


def oval(cx,cy,rx,ry,c,attr=''):
    return f'<ellipse cx="{cx}" cy="{cy}" rx="{rx}" ry="{ry}" fill="{c}" {attr}/>'


def box(left,top,w,h,color,r=0):
    return f'<rect x="{left}" y="{top}" width="{w}" height="{h}" rx="{r}" fill="{color}"/>'


def mics():
    # Shock mount and cradle under an engraved metal basket.
    out=line('M606 365L606 502Q609 518 648 523C684 526 678 560 691 620','#020307',12)
    out+=line('M600 355L600 643','url(#steel)',17)
    out+=box(593,350,14,274,"url(#steel)")
    out+=box(581,381,38,32,'url(#steel)',5)+box(587,410,26,43,'url(#steel)',3)
    out+=box(577,390,46,3,'#0b070a')+box(572,394,56,6,'#0c0912')
    out+=box(571,158,58,125,'#080911',25)
    out+=box(574,161,52,114,'url(#mesh)',23)
    for i in range(32):
        j=169+i*3
        dx=max(0,10-(j-168)*.7)
        out+=line(f'M{574+dx} {j} Q600 {j+3} {626-dx} {j}','#1b151d',1.25,.94)
    for i in range(16):
        j=577+i*3
        out+=line(f'M{j} {164+.018*(j-602)**2} L{j} 264','#141019',1,.88)
    out+=line('M572 254L572 188Q572 157 600 158Q627 159 627 188L627 260','url(#steel)',4)
    out+=box(596,159,7,106,'url(#steel)',2)
    out+=box(569,252,61,110,'#070811',6)+box(571,253,57,109,'url(#steel)',4)
    for j in [253,259,260,353,355]:
        out+=line(f'M570 {j} Q598 {j+2} 628 {j}','#0b0c12',2)
    out+=path("M601 272l9 9-9 10-9-10Z","#151626")
    out+=path("M601 275l6 6-6 7-6-7Z","#b0b0bb")
    out+=path("M601 277l4 4-4 5-4-5Z","#0c0810")
    out+=box(580,357,40,19,'url(#steel)',3)+box(585,373,30,12,'#080b11',3)
    for a in [1,-1]:
        def p(z): return 600+z*a
        out+=line(f'M{p(19)} 400L{p(26)} 393L{p(67)} 315V302', '#090910',9)
        out+=line(f'M{p(22)} 398L{p(68)} 314','#91383f' if a<0 else '#345784',2)
        out+=line(f'M{p(43)} 306L{p(43)} 360M{p(50)} 306L{p(67)} 359','#120f19',5)
    for j in (303,357):
        out+=oval(600,j,72,7,'none','stroke="#06050a" stroke-width="7"')
        out+=line(f'M527 {j}Q594 {j+13} 672 {j}','url(#steel)',2)
    for a,b in zip((532,550,573,599,624,648,668),(553,530,596,573,648,624,648)):
        out+=line(f'M{a} 302L{b} 362','#0b0b10',4)
    for a,b in [(553,577),(650,670),(626,600)]:
        out+=line(f'M{a} 305L{b} 359','#111017',4)
    for j in [539,568,598,626,658]:
        out+=box(j,297,5,16,'#030406',1)+box(j,352,5,16,'#040409',1)
    # Twin pop screens make the shared mic readable in profile.
    for a in [-1,1]:
        p=600+a*98
        out+=line(f'M600 419 C{p} 427 {p-4*a} 362 {p} 306','#05050b',7)
        out+=f'<g transform="rotate({-a*6},{p},241)">'
        out+=oval(p,241,16,72,'#080812','fill-opacity=".86" stroke="#07070a" stroke-width="5"')
        out+=path(f'M{p} 169Q{p+a*21} 203 {p+14*a} 273Q{p+18*a} 207 {p} 169','#e83b32' if a<0 else '#216cbd')
        out+=box(p-4,302,8,18,'#0a070c',3)+'</g>'
    return out


def headphones():
    o=line("M208 220C202 108 222 43 329 46Q383 48 413 94","#040408",21)
    o+=line("M198 210C195 114 223 27 342 37Q391 45 412 77","#8d1e25",2.7)
    o+=line("M211 209C201 152 224 45 307 49","#3b141c",5)
    o+=box(193,145,25,54,'url(#head)',4)+box(197,157,16,50,'#030407',2)
    o+=line("M204 147L199 140L218 136L220 175","#0e090d",4)
    o+='<g transform="rotate(-9,224,240)">'
    o+=oval(228,237,40,66,'#040407')
    o+=oval(215,234,32,64,'url(#head)')
    o+=oval(210,234,28,58,'#060509')
    o+=oval(206,234,23,50,'url(#head)')+oval(208,233,20,47,'#0e0a0f')
    o+=line("M196 193C179 216 186 263 204 279","#db3a37",2.5)
    o+=line("M194 202Q186 232 198 257","#661923",4)
    o+=line("M204 221V248M199 225V242M209 228V240","#81202a",2)
    o+='</g>'
    o+=line("M223 289C227 350 319 390 249 530","#040407",6)
    o+=line("M220 290C221 350 315 390 247 529","#811c23",1.8)
    return o


def artist(cap,split=None):
    # Each pose is a separate drawing with a shared pair of studio headphones.
    out=path('M-80 618L-4 500Q15 464 39 430L56 418L94 376Q143 355 174 342Q207 321 248 318L341 324L389 353L408 377L423 381L442 417L471 484L480 525L513 607L510 655H-90Z','url(#cloth)')
    out+=path('M-12 478L56 408L71 400L104 369L162 350L200 320L243 335L193 371L131 403L108 429L102 451L88 436L57 466L51 485L64 441Z','#240c13')
    out+=path('M3 486Q36 417 98 366L152 351L208 318L197 335L162 356L98 378L60 416L32 432Z','#b62427')
    out+=path('M39 426L91 370L148 350L109 372L78 388Z','#ff5651')
    out+=path('M268 322L277 373L319 417L380 384L397 318L383 271Z','#020206')
    out+=path('M232 323Q290 371 318 407L334 468L351 392L379 377L396 330L423 387Q406 371 376 395L352 420L339 489L309 420L298 402L246 367Z','#210e15')
    out+=path('M416 376L446 427L467 490L441 456L433 414L406 400L391 382Z','#56121a')
    out+=path('M351 396L374 371L398 361L391 371L370 377Z','#86222b')
    out+=line('M282 394Q312 476 287 545M365 411Q357 500 389 553','#49141c',4)
    out+=line('M282 394Q324 485 288 540M365 411Q362 500 390 551','#0a0509',6)
    out+=path('M74 543L131 424L185 400L134 400L110 417L94 475L62 504Z','#070407')
    out+=path('M141 407L162 398L216 415L273 493L264 447L206 398L141 380L113 405L128 402Z','#0c070c')
    out+=path('M72 446L101 404L169 376L197 379L153 382L101 410Z','#54111b')
    out+=path('M146 384L169 374L267 407L227 383Z','#360c14')
    out+=path('M102 557L148 482L160 439L161 488L204 472L156 516Z','#280d14')
    body=out
    out=''
    if not cap:
        out+=path("M144 354Q141 340 150 328L151 312Q122 297 128 280Q126 243 148 168Q163 137 180 108Q209 41 259 34C301 2 376 19 402 43Q426 63 438 110L456 145L453 181L444 234L434 275L408 316L408 343L418 379L388 370L388 322L218 354L194 378L141 355Z",'url(#hood)')
        out+=path("M135 294L130 277L148 201L164 135L198 82L233 54L200 104L184 151L175 213L157 249L182 264L185 323L210 354L145 339L173 333L162 298L156 308Z",'#320e14')
        out+=path("M132 270L150 180L187 98L183 113L176 140L157 236L141 262L140 284Z",'#ee3b36')
        out+=path("M191 119Q233 29 298 31Q391 12 416 68L368 50L331 59L283 75L265 89L228 149L216 194L211 140L240 70Z",'#1b0d12')
        out+=path("M182 113Q207 63 246 45L284 24L351 23L393 38L368 34L289 34L242 57L209 92Z",'#721924')
        out+=line("M165 138Q198 49 274 26Q322 7 371 24Q408 37 424 75",'#f6483f',2)
        out+=path("M273 349L222 254L213 191Q252 79 349 59Q423 59 442 148L434 177L402 225L365 264L308 352Z",'#13080d')
        out+=path("M233 195L259 134Q317 66 382 70L407 87Q358 75 331 88L298 103L264 161Z",'#52121a')
        out+=path("M244 170Q272 123 320 92L380 70Q429 84 445 164L426 188L409 277L386 306L344 316L285 299L243 261Z",'#020206')
        out+=path("M404 70L432 116L450 160L441 201L437 250L420 290L412 341L394 357L397 315L410 270L426 246L432 186L438 161L423 113Z",'#3e0b14')
        out+=path("M429 92L454 154L445 215L449 161L436 126Z",'#fd4d3b')
        out+=path("M438 191L421 212L437 248L447 264L437 270L436 290L424 311L419 341L413 355L385 357L345 350L320 327L276 326L269 245Z",'#030306')
        out+=path("M438 191L426 214L439 246L449 264L438 272L443 264L430 242L423 217Z",'#821926')
        out+=path("M291 281L321 341L377 369L355 363L290 331L248 287L249 266Z",'#0b060b')
        out+=path("M315 346L265 307L235 319L228 292L208 300L214 340L243 371L297 390L322 410L292 366Z",'#12080e')
        out+=path("M180 292L222 335L253 345L284 369L241 356L212 339L189 338L199 321Z",'#56121a')
        out+=path("M156 310L172 337L222 361L248 365L279 389L227 371L180 351L153 337Z",'#260b11')
        out+=path("M140 311L155 333L194 354L150 339L142 330Z",'#aa1f25')
    else:
        out+=path("M151 308L171 297L212 280L267 285L294 318L302 370L330 428L253 395L202 363L160 350L138 333Z",'url(#hood)')
        out+=path("M138 329L150 308L181 306L240 320L264 337L169 323L183 347Z",'#5a121b')
        out+=path("M219 160L283 72Q379 48 419 117Q428 135 427 175L422 207L418 220L441 252L435 259L424 261L428 272L424 278L423 292L415 306Q416 333 398 337L340 332L299 301L253 291L223 258Z",'#030306')
        out+=path("M427 156L424 205L418 222L442 251L436 259L421 261L428 270L424 265L414 259L432 250L414 222Z",'#67121c')
        out+=path("M419 299L411 315L405 330L377 335L390 331L407 326Z",'#6e1320')
        out+=path("M182 200L172 172L180 96L215 68L263 46L326 34L389 42L421 63L434 101L438 141L389 161L281 188L243 206Z",'url(#hood)')
        out+=path("M173 171L193 102L221 80L279 58L310 50L252 96L221 166L196 185Z",'#380f19')
        out+=path("M183 116L194 91L243 57L309 37L382 38L416 59L364 44L308 46L236 67L191 104Z",'#6e1722')
        out+=path("M380 43Q424 64 434 110L430 131L350 141Q366 71 343 47Z",'#0b060b')
        out+=path("M423 66L436 85L441 123L432 131L433 94Z",'#cc272b')
        out+=line("M294 57Q339 46 333 141M390 47Q418 69 418 108",'#41101a',1.8)
        out+=path("M206 192L243 164Q382 119 422 117L488 130L516 152L512 158L452 173L428 180L396 174L326 177L238 213L212 208Z",'#060409')
        out+=path("M302 177Q367 136 437 132Q496 133 516 155L498 160L446 167L400 157L366 161Z",'#220b12')
        out+=path("M300 174Q410 113 500 145L515 151L501 148Q424 118 300 174Z",'#ce2f27')
        out+=path("M404 161L488 151L515 155L508 162L460 176L439 175L473 165L401 165Z",'#030307')
        out+=path("M241 258L247 299L303 321L286 305L294 310L275 283L287 292L266 257Z",'#0b070a')
        out+=path("M216 299L273 339L290 349L305 394L262 364L233 362L177 329L220 337L246 349Z",'#11080e')
        out+=path("M417 276L384 301L361 311L317 285L327 304L382 335L410 327Z",'#070509')
    out+=headphones()
    head=out
    out=''
    if cap:
        # Hand holding the cup. Fingers disappear into shadow at the palm.
        out+=path('M-15 570L65 399L89 350L108 329L118 286L117 243L135 212L151 184L160 170Q169 159 177 165L172 193L189 162Q198 153 207 159L206 168L221 155Q232 151 235 159L228 178L237 173Q248 169 249 180L231 218L225 251L244 239L255 242L250 259L231 277L224 305L195 342L175 381L184 398L174 421L177 455L168 502L151 554L128 623H-12Z','#060509')
        out+=path('M89 358L113 326L118 284L119 238L160 171L174 163L170 178L145 218L137 240L134 278L124 304L117 349Z','#35101a')
        out+=path('M119 260L117 238L159 171L176 163L155 193L123 246Z','#d23132')
        out+=path('M143 255L143 222L180 178L195 160L205 160L201 169L166 209L152 235Z','#49121d')
        out+=path('M168 249L171 217L215 161L231 155L230 160L193 208L185 235Z','#30111a')
        out+=path('M195 237L202 207L230 176L246 174L229 184L212 216Z','#230c15')
        out+=path('M170 193L195 158L206 159L187 170Z M206 173L218 155L234 156L221 160Z','#a42328')
        out+=path('M225 255L244 239L253 244L239 248L223 278L212 306Z','#32101b')
        out+=path('M74 368L94 334L109 331L129 348L169 370L181 388L165 384L104 354Z','#48131c')
        out+=path('M31 471L56 406L83 361L132 393L163 403L102 400L67 429L47 447L61 445Z','#220d15')
        out+=path('M11 518L35 446L85 361L107 359L84 369L50 429Z','#7f1924')
        out+=path("M35 515L82 442L151 428L113 447L80 453Z M70 528L144 453L98 501Z",'#190b12')
    return {'body':body,'head':head,'hand':out}.get(split,body+head+out)


def over(bg,art,blue=False):
    rgba=illustration(art)
    if blue:
        rgba=rgba[:,::-1].copy()
        r,g,b=rgba[:,:,:3].transpose(2,0,1).copy()
        rgba[:,:,:3]=np.stack([b*.66,g+.29*(r-g),r*1.19],axis=2)
    m=rgba[:,:,3:]/255.
    return bg*(1-m)+rgba[:,:,:3]*m


def eyes(art,cx,cy,color,flip):
    # Two tiny pin lights, diffuse halos in the ink and a slight lens smear.
    for x0,y0,size in [(cx,cy,1.),(cx+flip*54,cy-5,.85)]:
        glare=wash(x0,y0,62,1.35)*.32+wash(x0,y0,100,4)*.058
        glare+=.13*wash(x0,y0,40,28)+.43*wash(x0,y0,18,13)
        glare+=wash(x0,y0,10*size,8*size)*1.18
        art+=tint(glare,color)
        art+=tint(cl(1.8*wash(x0,y0,6.6*size,4.8*size)),(255,251,241))


def finish(image,grain=1):
    # Screenprint bite and a few escaped flecks of paint.
    height,width=image.shape[:2]
    field=random.normal(size=(height,width)).astype(F)
    scratch=random.normal(size=(height,width)).astype(F)
    texture=field*4+gaussian_filter(field,1)*8+gaussian_filter(scratch,(.5,6))*8
    amount=cl(image.mean(axis=-1)/45+.18)
    image+=tint((texture+np.where(field>2.37,10,0))*amount*grain,(1.,.9,.94))
    return image


def flecks(src,count):
    sparks=np.zeros_like(src)
    for j in range(count):
        t=int(random.uniform(0,H))
        k=int(random.uniform(0,W))
        if (300<k<502 or 915<k<1130) and 125<t<425:continue
        col=(255,66,41) if k<W//2 else (39,141,255)
        if j%7==1:col=(255,212,168)
        r=random.integers(1,5 if j<40 else 3)
        sparks[t:t+r,k:k+int(r*.8)+1]=np.array(col)*random.uniform(.2,1.65)
    result=gaussian_filter(sparks,(.8,.7,0))+gaussian_filter(sparks,(3.5,3,0))*1.23
    return src+result*cl(1.-y[:,:,None]/640)


def save(name,data,dim=700,quality=91):
    im=Image.fromarray(np.clip(data,0,255).astype(np.uint8))
    im.save(root/(name+'.webp'),quality=quality,method=6)
    im.thumbnail((dim,dim),Image.Resampling.LANCZOS)
    im.save(dev/(name+'.png'))


def layers():
    target=brand
    bg=make_atmosphere()
    def png(name,a,scale=None):
        im=Image.fromarray(a.clip(0,255).astype(np.uint8))
        if scale:
            im=im.resize(scale,Image.Resampling.LANCZOS)
        im.save(target/(name+'.png'),optimize=True)
    p=Image.fromarray(finish(bg).clip(0,255).astype(np.uint8))
    p.save(target/'room.jpg',quality=94,subsampling=0,optimize=True)
    warp1=cloud(8,12)*.57+cloud(3,1)*.38+cloud(41,52)*.94
    warp2=cloud(5,3)*.42+cloud(18,12)*.45
    def ink(name,art,left=0,top=0,right=1200,bottom=620,flip=False):
        a=illustration(art)
        if flip:
            a=a[:,::-1].copy()
            r,g,b=a[:,:,:3].transpose(2,0,1).copy()
            a[:,:,:3]=np.stack([b*.66,g+.29*(r-g),r*1.19],axis=2)
        roi=np.s_[round(top*1.2):round(bottom*1.2),round(left*1.2):round(right*1.2)]
        out=a[roi].copy()
        for j in range(4):
            out[:,:,j]=map_coordinates(a[:,:,j],[(y*1.2+warp2)[roi],(x*1.2+warp1)[roi]],mode="reflect",order=1)
        # The still texture is baked into the shadows without dither around the edges.
        out[:,:,:3]=np.round(finish(out[:,:,:3],.82)/2)*2
        out[out[:,:,3]<1]=0
        png(name,out)
    ink('red',artist(False,'head'),110,0,480,430)
    ink('blue',artist(True,'head'),670,0,1090,440,True)
    ink('hand',artist(True,'hand'),900,120,1200,620,True)
    fill=oval(295,368,90,117,'#040408')+oval(226,322,60,63,'#040408')
    ink('jacket-red',artist(False,'body')+fill,0,230,530,620)
    ink('jacket-blue',artist(True,'body')+fill,670,230,1200,620,True)
    ink('mic',mics(),460,130,740,620)
    # A wispy transparent cloud with its own light. The animation draws the same
    # cloud twice with independent motion, so the streamers change shape.
    a=x+cloud(212,99)*92+cloud(62,41)*21+cloud(15,21)*4
    b=y+cloud(191,113)*56+cloud(67,64)*23+cloud(31,27)*8
    b+=cloud(96,39,a,b)*23
    v=cloud(151,45,a,b)*.8+cloud(46,28,a,b)*.24+cloud(25,12,a,b)*.09
    mask=cl(.4*np.exp(-np.abs(v)*4)+.19*np.exp(-np.abs(v)*1.7)+.16*cloud(83,42,a,b)+.08*cloud(14,8,a,b))
    mask=gaussian_filter(mask,1.1)*cl(np.minimum(x,1200-x)/166)*cl(np.minimum(y,620-y)/135)
    mask*=.8*wash(605,300,631,185)+.2
    rgb=tint(1-x/1200,(255,86,96))+tint(x/1200,(62,143,255))
    rgb+=tint(wash(570,336,280,450),(25,64,27))
    png('mist',np.dstack([rgb,mask*255]),(840,434))


def paint():
    bg=make_atmosphere()
    solo=over(bg*.5,'<g transform="translate(-232,-186) scale(1.79)">'+mics()+'</g>')
    solo+=tint(wash(685,343,130,250)*.55,(155,14,16))+tint(wash(981,213,150,315)*.74,(12,81,181))
    solo*=cl(.24+(x/1100))[:,:,None]
    save("mic",finish(flecks(solo,245))[60:655:1,::1],500,85)
    poster=over(bg,artist(False))
    poster=over(poster,artist(True),True)
    poster=over(poster,mics())
    # Light leaks from the monitors near the floor.
    fog=cl(.28+.4*cloud(150,52)+.18*cloud(57,30)+.1*cloud(18,12))
    poster+=tint(fog*wash(130,451,196,76)*.43,(162,34,39))
    poster+=tint(fog*wash(1033,447,307,98)*.42,(21,69,144))
    poster+=tint(fog*wash(659,339,363,183)*.22,(51,49,72))
    poster*=cl(1.-(y-369)/230)[:,:,None]
    poster+=tint(cl((y-370)/245),(6,7,11))
    warp1=cloud(8,12)*.57+cloud(3,1)*.38+cloud(41,52)*.94
    warp2=cloud(5,3)*.42+cloud(18,12)*.45
    for j in range(3):
        poster[:,:,j]=map_coordinates(poster[:,:,j],[y*1.2+warp2,x*1.2+warp1],mode="reflect",order=1)
    poster=flecks(poster,440)
    eyes(poster,344,203,(255,8,12),1)
    eyes(poster,1200-338,208,(2,97,255),-1)
    save('booth',finish(poster),960,92)


def record():
    N=780;v,u=np.indices((N,N),dtype=F)-N/2
    r=np.hypot(u,v)/N*2
    a=np.arctan2(v,u)
    def cone(phi,w):
        return np.exp(-(np.sin(a-phi)/w)**2)
    grooves=(.5+.5*np.cos(2*np.pi*r*63-a))**3
    grooves[r<.395]=0
    sheen=cone(-.9,.43)*37+cone(-.79,.12)*26+cone(.7,.28)*15+cone(-1.28,.05)*7
    base=10+sheen
    base+=np.sin(r*310)*3+np.cos(r*72)*2+grooves*15*(.62+sheen/50)
    for s in (.408,.594,.78,.933,.955,.972):
        base*=1-.56*np.exp(-((r-s)/.008)**2)
    red=cone(-1,.22)*76+cone(.48,.27)*42+cone(-.5,.08)*27
    blue=cone(1.96,.26)*76+cone(.22,.22)*63+cone(-.3,.12)*49
    art=tint(base,(.92,.94,1.12))
    art+=tint(red*cl(-u/51),(1,.05,.04))+tint(blue*cl(u/55),(.07,.47,1.))
    art+=tint(np.exp(-((r-.98)/.003)**2),(81,81,89))
    art+=tint(np.exp(-((r-.998)/.005)**2),(45,46,55))
    inner=cl(.5+(.318-r)*205)
    label=cl((v+.84*u)/31+.5)
    center=(tint(1-label,(211,28,41))+tint(label,(21,94,235)))*(.92+.12*np.sin(14*r))[:,:,None]
    center+=tint(np.exp(-((r-.293)/.002)**2),(110,112,108))
    center*=cl((r-.022)*510)[:,:,None]
    center+=tint(np.exp(-((r-.025)/.006)**2),(124,109,110))
    art=art*(1-inner[:,:,None])+inner[:,:,None]*center
    finish(art,.85)
    im=Image.fromarray(np.clip(art,0,255).astype(np.uint8))
    im.putalpha(Image.fromarray((cl(.999-r)*51200).clip(0,255).astype(np.uint8)))
    im.save(root/'vinyl.webp',quality=90,method=6)
    im.thumbnail((360,360));im.save(dev/'vinyl.png')
    logo=Image.open('assets/brand/logo_mark.png').convert('RGB')
    arr=np.asarray(logo)
    yy,xx=np.where(arr.max(axis=2)>125)
    logo=logo.crop((min(xx)-2,min(yy)-2,max(xx)+3,max(yy)+3))
    logo.thumbnail((340,160))
    logo.save(root/'mark.webp',quality=96,method=6)


def discs():
    # Diffraction bands reflected off the aluminium layer of a compact disc.
    v,u=np.indices((576,576),dtype=F)/288-1
    r=np.hypot(u,v)
    a=np.arctan2(v,u)
    def ray(at,width):
        return np.exp(-(np.sin(a-at)/width)**2)
    mix=ray(-.62,.23)+ray(.79,.27)
    light=112+28*np.cos(5*a)+71*ray(-.93,.28)+69*ray(.47,.23)+32*ray(1.28,.39)
    color=tint(light,(.94,.98,1.06))
    for c in range(3):
        color[:,:,c]+=mix*(18+71*np.cos((22*a+3*r)-2.1*c))
    color+=tint(np.sin(380*r),(5,5,6))
    for dist,low in ((.98,.76),(.95,.21),(.86,.11),(.42,.16),(.35,.5)):
        color*=1-tint(np.exp(-((r-dist)/.008)**2),(low,low,low))
    hub=tint(1+np.cos(4*a)*.46,(26,39,62))
    for d in (.33,.246,.137):
        hub+=tint(np.exp(-((r-d)/.013)**2),(164,169,179))
    color=np.where((r<.338)[:,:,None],hub,color)
    cd=Image.fromarray(np.clip(color,0,255).astype('uint8'))
    cd.putalpha(Image.fromarray((255*((r<.996)&(r>.125))).astype('uint8')))
    cd.resize((184,184),Image.Resampling.LANCZOS).save(brand/'cd.png',optimize=True)
    # A home-recorded mixtape, with a hand-lettered label and two different spools.
    tape=Image.new('RGBA',(864,556))
    d=ImageDraw.Draw(tape)
    d.rounded_rectangle((4,4,860,552),39,'#1b1d26','#7a859a',7)
    d.rounded_rectangle((18,18,846,538),30,'#202330','#0c0e14',7)
    d.rounded_rectangle((63,54,801,405),22,'#f5e8d9','#a79c96',6)
    for j,c in enumerate(('#a2112f','#ec333b','#ff6866','#557dea','#145aec','#0f2e76')):
        d.rectangle((68,169+35*j,796,204+35*j),c)
    d.polygon(((110,540),(153,431),(711,431),(755,540)),'#0f121a','#6c7483',4)
    d.rounded_rectangle((174,179,690,358),90,'#050508','#bcc1c7',5)
    d.rectangle((348,224,516,316),'#b0b9c4')
    for c,radius in ((267,134),(597,114)):
        d.chord((c-radius,269-radius,c+radius,269+radius),-19 if c==267 else 157,19 if c==267 else 203,'#36313b')
        d.ellipse((c-55,214,c+55,324),'#dbd8ce','#515566',8)
        d.ellipse((c-29,240,c+29,298),'#0b0d18')
        for angle in np.arange(0,2*np.pi,.79):
            x1,y1=np.array([np.cos(angle),np.sin(angle)])*31
            d.line((c+x1,269+y1,c+x1*.7,269+y1*.7),'#dbd8ce',8)
    for x1,y1 in [(47,46),(814,46),(47,511),(814,511),(432,450)]:
        d.ellipse((x1-11,y1-11,x1+11,y1+11),'#afb1bf')
        d.line((x1-7,y1-5,x1+6,y1+6),'#090b13',5)
    for x1 in (226,301,563,638):
        d.ellipse((x1-16,484,x1+16,516),'#08080a','#adb0ba',3)
    d.line((143,121,251,121),'#706768',4)
    d.line((614,121,718,121),'#706768',4)
    letters=[[(0,57),(15,0),(29,40),(54,0),(47,57)],[(0,57),(11,1)],
             [(0,57),(57,0)],[(9,0),(49,57)],[(0,3),(58,0)],[(31,2),(21,57)],
             [(0,58),(35,0),(43,58)],[(10,36),(42,33)],
             [(0,56),(11,1),(40,0),(47,10),(40,24),(5,31)],
             [(48,1),(10,3),(0,57),(49,53)],[(5,31),(40,28)]]
    for pts,xx in zip(letters,(258,331,351,351,418,418,466,466,527,585,585)):
        d.line([(xx+px,93+py-.039*(xx-250)) for px,py in pts],'#181927',10,joint='curve')
    tape.resize((258,166),Image.Resampling.LANCZOS).save(brand/'tape.png',optimize=True)
    Image.open(root/'vinyl.webp').resize((160,160),Image.Resampling.LANCZOS).save(brand/'vinyl.png',optimize=True)
    Image.open(root/'booth.webp').resize((640,331),Image.Resampling.LANCZOS).save(brand/'cover.jpg',quality=95,subsampling=0)
    Image.open(brand/'mist.png').save(root/'mist.webp',quality=76,method=6)


if __name__=='__main__':
    dev.mkdir(parents=True,exist_ok=True)
    brand.mkdir(parents=True,exist_ok=True)
    if 'discs' not in sys.argv:
        paint()
        record()
        random=np.random.default_rng(28284)
        layers()
    discs()
