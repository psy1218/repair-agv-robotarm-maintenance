"""Back covers for the Named7 bodies. x, h, d as in parts.py; d = 0 is the rear edge of the body walls."""
import sys, numpy as np
from matplotlib.textpath import TextPath
from matplotlib.font_manager import FontProperties
import parts as P
from manifold3d import JoinType
from parts import M, CS, box
T = 1.16
DEEP = 8                    # EQ-02 only
def slot(x, h, w, t): return CS.square((w-t, .01)).offset(t/2, JoinType.Round, 2, 32).translate((x+t/2, h))
def words(s, cx, ch, w):
    q = [p[:-1] if np.allclose(p[0], p[-1]) else p for p in TextPath((0, 0), s, size=20, prop=FontProperties(family='Arial', weight='bold')).to_polygons()]
    lo, hi = np.min([p.min(0) for p in q], 0), np.max([p.max(0) for p in q], 0); k = w/(hi-lo)[0]
    return CS([((p-(lo+hi)/2)*k+[cx, ch])[::-1] for p in q])
def cover(name, vents, deep=0):
    """deep moves the plate back by that many mm on a thin rim, for the camera cable."""
    plate = P.rect(0, 0, 184, 280)-P.rect(62, -1, 60, 19)                     # cable gate at the bottom
    plate -= CS.circle(13, 64).scale((1.3, 1)).translate((92, 282))           # finger notch at the top
    for h, x, w in vents: plate -= slot(x, h, w, 5)
    a = M.extrude(plate, T)
    a -= M.extrude(words(name, 92, 238, 74)+words('RE:PAIR', 92, 216, 54), 2).translate((0, 0, T-.44))
    lip = P.rect(1.3, 1.3, 181.4, 277.4)-P.rect(2.54, 2.54, 178.92, 274.92)
    for r in ((-5, 184, 194, 38), (-5, 255, 25, 30), (164, 255, 25, 30), (-5, -5, 25, 25), (164, -5, 25, 25), (58, -5, 68, 12), (72, 270, 40, 12)): lip -= P.rect(*r)
    a += M.extrude(lip, 6.1+deep).translate((0, 0, -6-deep))
    if deep:
        rim = P.rect(0, 0, 184, 280)-P.rect(.84, .84, 182.32, 278.32)
        # joins the lip to the rim
        tie = (P.rect(0, 0, 184, 280)-P.rect(1.4, 1.4, 181.2, 277.2)) ^ lip.offset(1.4, JoinType.Miter, 2)
        a += M.extrude(rim+tie, deep+.1).translate((0, 0, -deep))
        a -= box(62, -1, -deep-7, 60, 20, deep+9)+box(76, 270, -deep-7, 32, 12, deep+9)
    for x in (26, 156.8): a += box(x, 24, -3, 1.24, 232, 3.1)                 # stiffeners
    return a
rows = lambda hs, x=36, w=112: [(h, x, w) for h in hs]
def reset_cover(): return cover('EQ-01', rows(range(40, 101, 12)))
def clean_cover(): return cover('EQ-02', rows(range(34, 107, 12))+rows((118, 130, 142, 154)), DEEP)  # more air for the Pi 5, none behind the camera
DR, DC = 76, 84+DEEP
def check():
    body, car, push, btn = P.reset(); r = reset_cover().translate((0, 0, DR)); br = P.brace().translate((0, 0, P.BACK))
    b, bar, rails, caps = P.clean(); c = clean_cover().translate((0, 0, DC)); at = lambda m: m.translate((P.CX, P.CH, P.SLOT+1.5)); cam = P.camera()
    for n, x, y in [('reset/body', r, body), ('reset/brace', r, br), ('clean/body', c, b), ('clean/rail', c, rails[0]), ('clean/rail2', c, rails[1]), ('clean/cap', c, caps[0]), ('clean/cap2', c, caps[1]), ('clean/holder', c, at(P.holder())), ('clean/lid', c, at(P.lid())), ('clean/conn', c, at(cam['black']))]:
        print(n, 'overlap', round((x ^ y).volume(), 2), 'gap', round(x.min_gap(y, 30), 2))
    for n, m in (('EQ-01', r), ('EQ-02', c)): print(n, m.status(), len(m.decompose()), 'g', round(m.volume()/1000*1.24, 1))
def pictures(q):
    from render import render, W3, F, label, sheet, IV, NEW, NEW2, PCB, BLK, RIB, Image, ImageDraw
    body, car, push, btn = P.reset(); b, bar, rails, caps = P.clean(); br = P.brace().translate((0, 0, P.BACK)); o = (P.CX, P.CH, P.SLOT+1.5); cam = P.camera()
    NC = (.96, .74, .42); BL = (.80, .84, .90)
    if sys.argv[1] == 'a':
        s = (225, 0, 0)
        im, at = render([(W3(body), IV), (W3(reset_cover(), (0, 0, DR)), NC), (W3(b, s), IV), (W3(clean_cover(), (225, 0, DC)), NC)], (-430, 800, 470), (-205, 60, 118), 33, 895, 870, 0, q)
    else:
        board = [(W3(P.box(10, .9, 12, 163, 10, 55)), (.97, .97, .98)), (W3(P.box(62, 14, 28, 50, 4, 27)), BLK)]
        # EQ-02 cut at the camera height, seen from above
        cut = lambda m: m-box(-50, 206, -60, 300, 200, 300); mv = lambda m: m.translate(o)
        things = [(b, IV), (bar, IV), (mv(P.holder()), NEW), (mv(P.lid()), NEW2), (mv(cam['pcb']), PCB), (mv(cam['black']), BLK), (clean_cover().translate((0, 0, DC)), NC)]+[(m, BL) for m in rails+caps]
        im, at = render([(W3(cut(m)), k) for m, k in things]+[(W3(mv(cam['ribbon'])), RIB)], (-92, 40, 640), (-92, 52, 206), 26, 895, 870, 0, q)
    d = ImageDraw.Draw(im)
    if sys.argv[1] == 'a':
        label(d, at, (92, 20, DR), '케이블 출구', (170, 770)); label(d, at, (225+100, 70, DC), '통풍구', (560, 800)); label(d, at, (92, 272, DR), '손가락 홈', (250, 70))
    else:
        label(d, at, (92, 206, 81), '카메라 틀', (447, 330), '#c2500a'); label(d, at, (40, 206, 92.5), '덮개', (690, 90)); label(d, at, (5, 206, 60), '기존 레일', (790, 330))
        label(d, at, (92, 206, 87), '여유 10.5mm (케이블 자리)', (300, 90), '#0b6e72')
    im.save(sys.argv[3])
def join(a, b):
    from render import sheet, Image
    sheet('BackCovers.png', '뒷면 덮개  EQ-01 · EQ-02 (EQ-02는 8mm 깊게)', Image.open(a), Image.open(b), '뒤에서 본 닫은 모습', 'EQ-02를 카메라 높이에서 잘라 위에서 본 모습')
def stl():
    import export
    for n, m in (('EQ01_Back', reset_cover()), ('EQ02_Back', clean_cover())): export.save(n+'.stl', [export.flat(m.rotate((180, 0, 0)))])
if __name__ == '__main__':
    if len(sys.argv) == 1: check(); stl()
    elif sys.argv[1] == 'join': join(*sys.argv[2:])
    else: pictures(int(sys.argv[2]))
