import sys, numpy as np
from PIL import Image, ImageDraw, ImageFont
from embreex import rtcore_scene as rs
from embreex.mesh_construction import TriangleMesh
import parts as P
IV, NEW, NEW2, PCB, BLK, RIB, PUSH = (.93,.89,.79), (.95,.47,.12), (.10,.58,.60), (.12,.45,.22), (.10,.10,.12), (.93,.93,.95), (.93,.89,.79)
W3 = lambda m, o=(0, 0, 0): (P.tris(m)+np.array(o, float))[:, :, [0, 2, 1]]*[-1, 1, 1]      # (x,h,d) -> world, z up, +y = behind
def render(items, eye, target, fov, W, H, floor, SS=2, seed=1):
    w, h = W*SS, H*SS; T = np.concatenate([t for t, c in items]); C = np.concatenate([np.tile(c, (len(t), 1)) for t, c in items])
    g = 6000.; T = np.concatenate([T, [[[-g,-g,floor],[g,-g,floor],[g,g,floor]], [[-g,-g,floor],[g,g,floor],[-g,g,floor]]]]); C = np.concatenate([C, [(.50,.57,.66)]*2])
    N = np.cross(T[:,1]-T[:,0], T[:,2]-T[:,0]); N /= np.linalg.norm(N, axis=1, keepdims=True)+1e-12
    sc = rs.EmbreeScene(); TriangleMesh(sc, T.astype('f4')); eye, target = np.array(eye, float), np.array(target, float)
    f = target-eye; f /= np.linalg.norm(f); r = np.cross(f, [0,0,1]); r /= np.linalg.norm(r); u = np.cross(r, f); k = np.tan(np.radians(fov/2))
    rng = np.random.default_rng(seed); img = np.zeros((h, w, 3)); L = f*-.6+r*-.45+np.array([0,0,.75]); L /= np.linalg.norm(L)
    for y0 in range(0, h, 100):
        yy, xx = np.mgrid[y0:min(h, y0+100), 0:w]
        d = f+((xx.ravel()+.5)/w*2-1)[:,None]*k*r+(1-(yy.ravel()+.5)/h*2)[:,None]*k*h/w*u; d /= np.linalg.norm(d, axis=1, keepdims=True)
        res = sc.run(np.broadcast_to(eye, d.shape).astype('f4').copy(), d.astype('f4'), output=1); i = np.where(res['primID'] >= 0, res['primID'], len(T)-1)
        p, n = eye+d*res['tfar'][:,None], N[i].copy(); n[(n*d).sum(1) > 0] *= -1; p += n*.03; sky = np.zeros(len(p)); sun = np.zeros(len(p))
        for s in range(20):
            v = rng.normal(size=p.shape); v /= np.linalg.norm(v, axis=1, keepdims=True); v += n*1.001; v /= np.linalg.norm(v, axis=1, keepdims=True)
            sky += (sc.run(p.astype('f4'), v.astype('f4'), query='OCCLUDED') < 0)/20
        for s in range(6):
            v = L+rng.normal(size=p.shape)*.07; v /= np.linalg.norm(v, axis=1, keepdims=True); sun += (sc.run(p.astype('f4'), v.astype('f4'), query='OCCLUDED') < 0)*np.clip((n*v).sum(1), 0, 1)/6
        img[yy.ravel(), xx.ravel()] = C[i]*(.20+.52*sky[:,None]+.60*sun[:,None])
    im = Image.fromarray((np.clip(img, 0, 1)**(1/1.5)).reshape(H, SS, W, SS, 3).mean((1, 3)).__mul__(255).astype('u1'))
    def at(q): q = np.array([-q[0], q[2], q[1]], float)-eye; z = q@f; return (W/2*(1+q@r/z/k), H/2*(1-q@u/z/k*W/H))
    return im, at
F = lambda s, b=1: ImageFont.truetype('malgunbd.ttf' if b else 'malgun.ttf', s)
def label(d, at, p, text, xy, color='#14233c'):
    q = at(p); x0, y0, x1, y1 = d.textbbox(xy, text, font=F(25), anchor='mm'); e = (min(max(q[0], x0), x1), y1+8 if q[1] > y1 else y0-8)
    d.line([e, q], fill=color, width=3); d.ellipse([q[0]-6, q[1]-6, q[0]+6, q[1]+6], fill=color)
    d.rounded_rectangle([x0-12, y0-8, x1+12, y1+8], 9, fill='white', outline=color, width=2); d.text(xy, text, font=F(25), fill=color, anchor='mm')
def sheet(name, title, a, b, ta, tb):
    im = Image.new('RGB', (1800, 1010), '#f4f6f9'); d = ImageDraw.Draw(im); im.paste(a, (0, 80)); im.paste(b, (905, 80))
    d.text((30, 40), title, font=F(38), fill='#14233c', anchor='lm'); d.text((1770, 40), '색은 구분용 · 실제 출력은 아이보리', font=F(23, 0), fill='#55627a', anchor='rm')
    for x, t in ((447, ta), (1352, tb)): d.text((x, 982), t, font=F(27), fill='#14233c', anchor='mm')
    im.save(name)
q = int(sys.argv[2]) if __name__ == "__main__" and len(sys.argv) > 2 else 1
BRD = (.97,.97,.98)
if __name__ != "__main__": pass
elif sys.argv[1] == "reset":
    body, car, push, btn = P.reset(); br = P.brace().translate((0, 0, P.BACK))
    board = [(W3(P.box(10, .9, 12, 163, 10, 55)), BRD), (W3(P.box(62, 14, 28, 50, 4, 27)), BLK)]
    leds = [(W3(P.M.cylinder(9, 2.6, 2.6, 32).translate((x, 263, -4))), c) for x, c in ((144, (.1,.75,.3)), (168, (.9,.1,.1)))]
    a, at = render([(W3(body), IV), (W3(car), (.70,.78,.90)), (W3(push), IV), (W3(btn), PCB), (W3(br), NEW)]+board+leds, (150, 640, 400), (-92, 30, 145), 32, 895, 870, 0, q)
    d = ImageDraw.Draw(a); label(d, at, (92, 214, 32), '가로 지지대 (새 부품)', (447, 60), '#c2500a'); label(d, at, (181, 206, 45), '날개를 옆벽에 접착', (705, 560), '#c2500a')
    label(d, at, (158, 206, 44), 'LED 전선 고리', (760, 150), '#c2500a'); label(d, at, (60, 165, 2.6), '지지판 (안쪽 부착)', (170, 640))
    cut = lambda m: m-P.box(-50, 206, -60, 300, 200, 300)
    b, at = render([(W3(cut(m)), c) for m, c in ((body, IV), (car, (.62,.72,.92)), (push, (.62,.86,.70)), (btn, PCB), (br, NEW))], (-92, -70, 640), (-92, 24, 206), 21, 895, 870, 0, q)
    d = ImageDraw.Draw(b)
    label(d, at, (92, 206, 6), '버튼 바로 뒤를 받침', (447, 130), '#c2500a'); label(d, at, (51, 206, 6), '지지판 양끝도 받침', (720, 200), '#c2500a')
    label(d, at, (62, 206, -6), '누름판', (690, 760)); label(d, at, (118, 206, 1.8), '지지판', (190, 760))
    x, y = at((92, 206, -10)); d.line([(x, y+95), (x, y+22)], fill='#d11f2f', width=9); d.polygon([(x-17, y+26), (x+17, y+26), (x, y)], fill='#d11f2f'); d.text((x, y+118), '누르는 힘', font=F(26), fill='#d11f2f', anchor='mm')
    sheet('RESET_Brace.png', 'EQ-01 RESET 가로 지지대  v2', a, b, '뒤에서 본 조립 모습', '버튼 높이에서 잘라 위에서 본 모습')
else:
    body, bar, rails, caps = P.clean(); c = P.camera(); K = P.SLOT+1.5; o = (P.CX, P.CH, K); cam = [(c['pcb'], PCB), (c['black'], BLK), (c['ribbon'], RIB)]
    OLD = (.80,.84,.90); fixed = [(W3(m), OLD) for m in rails+caps]
    a, at = render([(W3(body), IV), (W3(bar), IV), (W3(P.holder(), o), NEW), (W3(P.lid(), o), NEW2)]+fixed+[(W3(m, o), k) for m, k in cam], (-250, 640, 420), (-92, 30, 150), 32, 895, 870, 0, q)
    d = ImageDraw.Draw(a); label(d, at, (105, 219, 81), '카메라 고정 틀 (새 부품)', (450, 60), '#c2500a'); label(d, at, (137, 190.5, 76), '기존 바 (Recommended)', (690, 560)); label(d, at, (8, 196, 78), '기존 레일', (120, 560))
    s = lambda k, up=0: (P.CX, P.CH+up, K+k)
    b, at = render([(W3(bar), IV), (W3(P.holder(), s(20)), NEW), (W3(P.lid(), s(62, 34)), NEW2)]+[(W3(m, s(42)), k) for m, k in cam], (-215, 285, 330), (-95, 107, 206), 27, 895, 870, 130, q)
    d = ImageDraw.Draw(b)
    label(d, at, (P.CX+18, P.CH+8, K+25), '① 틀: 바 뒤에 접착', (690, 130), '#c2500a'); label(d, at, (P.CX, P.CH-3, K+43), '② 카메라 넣기', (130, 520)); label(d, at, (P.CX+12, P.CH+45, K+67), '③ 뚜껑: 위에서 밀기', (200, 60), '#0b6e72')
    sheet('CLEAN_CameraHolder.png', 'EQ-02 CLEAN 카메라 고정 틀  v2', a, b, '뒤에서 본 조립 모습', '조립 순서 (펼친 모습)')
