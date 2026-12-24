"""EQ-02 free-standing sponge cradle picked up in the same arm pose that wipes the window. mm.
Local axes: x reach from the arm yaw axis, y sideways, z height. Finger size and arm angles are calculated, not measured."""
import sys, numpy as np
from math import *
import parts as P
from manifold3d import Manifold as M
D, YAW = 170, 45                         # AGV body front (not gripper, not camera) to panel, set by the user
R = D+54                                 # yaw axis is 54 behind the body front
box = lambda x, y, z, w, t, h: M.cube((w, t, h)).translate((x, y, z))
def ik(x, z):
    h, v = x, z-95; d = hypot(h, v); a = atan2(v, h)+acos((93**2+d*d-174**2)/(2*93*d)); e = (93*cos(a), 95+93*sin(a))
    return e, degrees(atan2(z-e[1], x-e[0]))
START = WIPE = (R-20, 205)               # fingertip height is the window centre, 20 of the sponge stays in front
F0, F1 = ik(*START)[1], ik(*WIPE)[1]
TILT = F0-F1                             # zero: same pose, so the sponge stays upright
pose = lambda m, tip, deg: m.rotate((0, -deg, 0)).translate((tip[0], 0, tip[1]))
def sponge(tip=START, deg=None): return pose(box(-25, -25, -30, 45, 50, 60), tip, TILT if deg is None else deg)
T, GAP, CX, FLOOR = 2.4, .4, START[0]-2.5, 175        # board thickness, slot play, column centre, tray floor
def parts():
    """Four flat prints: tray, base and two boards that cross. Assembled position. Tabs go through the tray floor and the base."""
    a, b, z = -27.5, 27.5, FLOOR; hull = lambda *m: M.batch_hull(list(m))
    out = hull(box(a-3, -33, z-3, 61, 66, 1), box(a-3, -33, z+4, 61, 66, 1), box(a-3, -38, z+11, 61, 76, 1))
    inn = hull(box(a, -30, z, 55, 60, 5), box(a, -35, z+11.5, 55, 70, 1))
    tray = out-inn-box(a-9, -60, z+8, 9.1, 120, 60)
    base = box(-50, -50, 0, 100, 100, 3); w, mid = 54, (z-3)/2
    A = box(-w/2, -T/2, 3, w, T, z-6)
    for x in (-24, 10):
        A += box(x, -T/2, .2, 14, T, 3)+box(x, -T/2, z-3.5, 14, T, 3.3)
        for h in (-1, z-4): 
            c = box(x-.2, -T/2-GAP/2, h, 14.4, T+GAP, 5)
            tray -= c+c.rotate((0, 0, 90)); base -= c+c.rotate((0, 0, 90))
    B = A.rotate((0, 0, 90)); k = (T+GAP)/2
    A -= box(-k, -9, mid-.2, 2*k, 18, 200); B -= box(-9, -k, -9, 18, 2*k, mid+9.2)
    return [m.translate((CX, 0, 0)) for m in (tray, A, B, base)]
def cradle(): return sum(parts(), M())
def fingers(gap, tip, f): return [pose(box(-58, s, -9, 58, 11, 18), tip, f) for s in (gap/2, -gap/2-11)]
def link(p, q, w): return M.batch_hull([M.sphere(w/2, 24).translate(c) for c in (p, q)])
def arm(tip):
    e, f = ik(*tip); s = (tip[0]-75*cos(radians(f)), 0, tip[1]-75*sin(radians(f)))
    return [link((0, 0, 95), (e[0], 0, e[1]), 26), link((e[0], 0, e[1]), s, 26), pose(box(-78, -34, -14, 20, 68, 28), tip, f)]
def place(m, yaw): return m.rotate((0, 0, 90-yaw)).translate((-92, -R, 0))
if __name__ == '__main__':
    q = int(sys.argv[1]); from render import *
    print('forearm initial %.1f wiping %.1f tilt %.1f' % (F0, F1, TILT))
    wb = P.clean()[0].rotate((90, 0, 0)).scale((-1, -1, 1)); cr = cradle(); st = place(cr, YAW)
    G0 = fingers(50, START, F0)+arm(START); G1 = fingers(50, WIPE, F1)+arm(WIPE); S0, S1 = sponge(), sponge(WIPE, 0)
    agv = M.cube((192, 190, 95)).translate((-188, -D-190, 0)); v = lambda x: round(x, 1)
    ps = parts(); print('part overlap', [v((ps[i]^ps[j]).volume()) for i in range(4) for j in range(i)], 'each solid', [len(m.decompose()) for m in ps])
    print('board slides down', v(max((ps[1]^ps[2].translate((0, 0, u))).volume() for u in range(0, 180, 6))))
    print('height', v(cr.bounding_box()[5]))
    print('pick up overlap', [v((m^cr).volume()) for m in [S0]+fingers(60, START, F0)+G0], 'fingers/tray gap', v(min(m.min_gap(cr, 99) for m in fingers(60, START, F0))))
    print('lift 15 then back 80', v(max((m.translate(t)^cr).volume() for m in [S0]+G0 for t in [(0, 0, z) for z in range(0, 16)]+[(-x, 0, 15) for x in range(0, 81, 4)])))
    print('wiping gap', v(min(place(m, y).min_gap(st, 300) for y in (-6, 0, 6) for m in G1+[S1])), 'panel', v(wb.min_gap(st, 300)), 'AGV', v(agv.min_gap(st, 300)))
    side = lambda m, x, y: (place(m.translate((-x, 0, 0)), y)^place(S0, YAW)).volume()
    print('open fingers swing past the sponge, pulled back:', {x: v(max(side(m, x, y) for m in fingers(60, START, F0) for y in range(0, 46, 3))) for x in (0, 20, 30, 40)})
    for z in (193, 205, 217): print('wiping z', z, 'sponge face off by %.1f deg' % (ik(R-20, z)[1]-F1))
    c = place(cr, YAW).bounding_box(); cc = CX; sx = cc*sin(radians(YAW)); sy = R-cc*cos(radians(YAW))
    print('stand centre: side %.1f, from panel %.1f' % (sx, sy))
    TR = P.tris; SP = (.95, .80, .20); GR = (.55, .60, .68); AG = (.36, .42, .52)
    a, at = render([(TR(wb), IV), (TR(agv), AG), (TR(st), NEW), (TR(place(S0, YAW)), SP)]+[(TR(place(m, YAW)), GR) for m in G0], (-300, -760, 560), (-20, -130, 135), 38, 895, 870, 0, q)
    d = ImageDraw.Draw(a); W = lambda x, y, z: (lambda b: (-b[0], b[2], b[1]))(place(box(x, y, z, .1, .1, .1), YAW).bounding_box()[:3])
    label(d, at, W(200, 0, 235), '스펀지', (740, 150), '#7a5c00'); label(d, at, W(200, -20, 120), '거치대', (780, 420), '#c2500a'); label(d, at, (92, 205, 0), 'CLEAN 검사창', (230, 60)); label(d, at, (92, 95, -D-120), 'AGV', (120, 700))
    # top view
    def canvas(): im = Image.new('RGB', (895, 870), '#e9eef5'); return im, ImageDraw.Draw(im)
    def poly(d, m, X, c, o='#33415c'):
        for g in m.project().to_polygons(): d.polygon([X(*p) for p in g], fill=c, outline=o)
    def dim(d, p, q, text, xy, col='#c2182b'):
        d.line([p, q], fill=col, width=4); n = np.array([q[1]-p[1], p[0]-q[0]], float); n *= 11/np.linalg.norm(n)
        for e in (p, q): d.line([e[0]-n[0], e[1]-n[1], e[0]+n[0], e[1]+n[1]], fill=col, width=4)
        x0, y0, x1, y1 = d.textbbox(xy, text, font=F(26), anchor='mm'); d.rectangle([x0-7, y0-5, x1+7, y1+5], fill='white'); d.text(xy, text, font=F(26), fill=col, anchor='mm')
    im, d = canvas(); k = 1.85; X = lambda x, y: (395+(x+92)*k, 210-y*k)
    poly(d, wb, X, '#efe4ca'); poly(d, agv, X, '#7d8ca6'); poly(d, st, X, '#f39a4a')
    for m in G1: poly(d, place(m, 0), X, '#d5dbe5', '#9aa6ba')
    poly(d, place(S1, 0), X, '#fbf0a6', '#b5a84a')
    for m in G0[::-1]: poly(d, place(m, YAW), X, '#aeb9ca')
    poly(d, place(S0, YAW), X, '#f6d53b'); x, y = X(-92, -R); d.ellipse([x-9, y-9, x+9, y+9], fill='#14233c')
    dim(d, X(-205, 0), X(-205, -D), '17cm', (100, 365)); d.line([X(-215, -D), X(-188, -D)], fill='#c2182b', width=2)
    dim(d, X(sx-92, 0), X(sx-92, -sy), '%.1fcm' % (sy/10), (725, 260)); d.line([X(0, 0), X(sx-82, 0)], fill='#c2182b', width=2)
    dim(d, X(-92, 105), X(sx-92, 105), '%.1fcm' % (sx/10), (525, 45))
    for u in (-92, sx-92): d.line([X(u, 112), X(u, 0)], fill='#c2182b', width=1)
    x, y = X(sx-92, -sy); d.ellipse([x-8, y-8, x+8, y+8], fill='#c2182b')
    for t, p in (('CLEAN 설비', (310, 130)), ('AGV', (395, 780))): d.text(p, t, font=F(30), fill='#14233c', anchor='mm')
    d.text((750, 520), '거치대', font=F(28), fill='#b04a00', anchor='mm')
    sheet('Sponge_Layout.png', 'CLEAN 스펀지 거치대 (창 높이, 각도 없음)', a, im, '닦는 자세 그대로 옆에서 집는 모습', '위에서 본 배치 (빨간 점 = 기둥 가운데)')
    # side views, same scale: picking in the initial pose, wiping at the window
    im, d = canvas(); k = 1.32; flat = lambda m: m.rotate((-90, 0, 0))       # (x, y, z) -> (x, z)
    for ox, oy, S, G, extra in ((210, 415, S0, G0, [(cr, '#f39a4a')]), (210, 840, S1, G1, [(box(R, -92, 0, 84, 184, 280)-box(R-1, -45, 163, 3, 90, 84), '#efe4ca')])):
        X = lambda x, z: (ox+x*k, oy-abs(z)*k)
        poly(d, flat(box(-136, -96, 0, 190, 192, 95)), X, '#7d8ca6')
        for m, c in extra: poly(d, flat(m), X, c)
        poly(d, flat(S), X, '#f6d53b')
        for m in G[::-1]: poly(d, flat(m), X, '#aeb9ca')
        d.line([20, oy, 875, oy], fill='#33415c', width=3)
    d.line([X(R, 163), X(R, 247)], fill='#2b7de9', width=8); d.text((690, 575), '검사창', font=F(26), fill='#1b5fc0', anchor='mm')
    d.text((24, 30), '① 거치대에서 집기', font=F(28), fill='#14233c', anchor='lm'); d.text((24, 455), '② 창 닦기 (같은 팔 자세)', font=F(28), fill='#14233c', anchor='lm')
    X = lambda x, z: (210+x*k, 415-z*k); dim(d, X(300, 0), X(300, 205), '20.5cm', (725, 230)); d.line([X(204, 205), X(310, 205)], fill='#c2182b', width=2)
    b, at = render([(TR(cr), NEW), (TR(S0.translate((-10, 0, 55))), SP)]+[(TR(m.translate((-10, 0, 55))), GR) for m in G0[:2]+G0[4:]], (-95, -420, 430), (200, 0, 185), 28, 895, 870, 0, q); d = ImageDraw.Draw(b)
    V = lambda x, y, z: (lambda b: (-b[0], b[2], b[1]))(pose(box(x, y, z, .1, .1, .1), START, TILT).bounding_box()[:3])
    label(d, at, V(25, 0, -22), '안쪽 폭 6cm', (720, 330), '#c2500a'); label(d, at, V(0, -35, -20), '안쪽 깊이 5.5cm', (700, 560), '#c2500a')
    label(d, at, tuple(np.array(V(15, -25, 15))+(10, 55, 0)), '스펀지 폭 5 × 깊이 4.5cm', (640, 50), '#7a5c00')
    sheet('Sponge_Stand.png', '스펀지 거치대 6차 안 (창 높이, 각도 없음)', im, b, '옆에서 본 두 자세', '스펀지를 똑바로 받침')
