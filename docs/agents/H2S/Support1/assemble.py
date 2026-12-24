"""Animated assembly of the CLEAN camera holder: CLEAN_Assembly.gif and CLEAN_Steps.png."""
import sys
from concurrent.futures import ProcessPoolExecutor
from render import *
WW, HH = 760, 560
TXT = ['② 틀을 바 뒷면 가운데에 붙여요', '③ 카메라를 뒤에서 넣어요 (렌즈 먼저, 케이블 아래)', '④ 뚜껑을 위에서 아래로 밀어요', '⑤ 완성된 바를 레일 홈에 위에서 내려요', '⑥ 레일 캡을 위에서 씌워요', '① 뚜껑 안쪽의 긴 돌기 2개(빨강)를 잘라내요']
PAD = P.box(-20, -12, 0, 40, 24, 2.59)
LID = P.lid()-PAD                         # the first printed lid needs its two pads cut off
def frame(a):
    step, t, still = a; e = t*t*(3-2*t); g = lambda k: 1 if step > k else (e if step == k else 0)
    if step == 5:                           # inner face of the lid, pads lifting away
        it = [(P.tris(LID.rotate((180, 0, 0)).translate((0, 0, 5))), NEW2), (P.tris((P.lid()^PAD).rotate((180, 0, 0)).translate((0, 0, 5+14*e))), (.90, .12, .12))]
        im, _ = render(it, (45, -75, 75), (0, -3, 4), 32, WW, HH, 0, 2 if still else 1); return titled(im, step)
    body, bar, rails, caps = P.clean(); c = P.camera(); K = P.SLOT+1.5
    lift = 75*(1-g(3)) if step >= 3 else 75
    o = lambda dz=0, dh=0: (P.CX, P.CH+dh+lift, K+dz)
    it = [(W3(bar, (0, lift, 0)), IV), (W3(P.holder(), o(45*(1-g(0)))), NEW)]
    if step >= 1: it += [(W3(m, o(50*(1-g(1)))), k) for m, k in ((c['pcb'], PCB), (c['black'], BLK), (c['ribbon'], RIB))]
    if step >= 2: it.append((W3(LID, o(0, 45*(1-g(2)))), NEW2))
    if step < 3: eye, tar, fov, fl = (-225, 300, 385), (-95, 95, P.CH+lift+2), 27, 150
    else:
        eye, tar, fov, fl = (-300, 520, 470), (-92, 50, 205), 27, 0
        it += [(W3(body), IV)]+[(W3(m), (.60, .68, .80)) for m in rails]
        if step == 4: it += [(W3(m, (0, 50*(1-g(4)), 0)), (.35, .50, .80)) for m in caps]
    im, _ = render(it, eye, tar, fov, WW, HH, fl, 2 if still else 1)
    return titled(im, step)
def titled(im, step):
    out = Image.new('RGB', (WW, HH+64), '#f4f6f9'); out.paste(im, (0, 64)); d = ImageDraw.Draw(out); d.text((22, 32), TXT[step], font=F(27), fill='#14233c', anchor='lm')
    return out
if __name__ == '__main__':
    N = 9; jobs = [(s, i/(N-1), 0) for s in (5, 0, 1, 2, 3, 4) for i in range(N)]
    with ProcessPoolExecutor(6) as ex: fr = list(ex.map(frame, jobs)); st = list(ex.map(frame, [(s, .35, 1) for s in (5, 0, 1, 2, 3, 4)]))
    dur = [900 if i == 0 else 1500 if i == N-1 else 130 for s in range(6) for i in range(N)]
    pal = [f.quantize(128, dither=0) for f in fr]
    pal[0].save('CLEAN_Assembly.gif', save_all=True, append_images=pal[1:], duration=dur, loop=0)
    sh = Image.new('RGB', (WW*3+20, (HH+64)*2+10), 'white')
    for i, f in enumerate(st): sh.paste(f, (i % 3*(WW+10), i//3*(HH+74)))
    sh.save('CLEAN_Steps.png')
