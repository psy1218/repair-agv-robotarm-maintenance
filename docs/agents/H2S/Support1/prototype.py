"""Sponge_Prototype.png in the real colour and Sponge_Stand.stl with the four flat parts."""
import sys, sponge as S
from render import *
from export import save, flat
q = int(sys.argv[1]); ps = S.parts(); tr, A_, B_, ba = ps; TR = P.tris; SP = (.95, .80, .20); c = S.CX
up = lambda m: flat(m) if m.bounding_box()[4]-m.bounding_box()[1] > 100 else flat(m.rotate((0, 0, 90)))   # long side along y
plate = [flat(ba), flat(tr).translate((0, 106, 0)), up(A_.rotate((90, 0, 0))).translate((106, 0, 0)), up(B_.rotate((0, 90, 0))).translate((166, 0, 0))]
for m in plate: print([round(x, 1) for x in m.bounding_box()])
print('plate overlap', max((plate[i]^plate[j]).volume() for i in range(4) for j in range(i))); save('Sponge_Stand.stl', plate)
A, a1 = render([(TR(m), IV) for m in ps]+[(TR(S.sponge()), SP)], (c-400, -520, 360), (c, 0, 112), 29, 895, 870, 0, q); d = ImageDraw.Draw(A)
def dim(p, r, text, xy):
    p, r = a1((-p[0], p[2], p[1])), a1((-r[0], r[2], r[1])); d.line([p, r], fill='#c2182b', width=4)
    for e in (p, r): d.ellipse([e[0]-6, e[1]-6, e[0]+6, e[1]+6], fill='#c2182b')
    x0, y0, x1, y1 = d.textbbox(xy, text, font=F(26), anchor='mm'); d.rectangle([x0-7, y0-5, x1+7, y1+5], fill='white'); d.text(xy, text, font=F(26), fill='#c2182b', anchor='mm')
top = tr.bounding_box()[5]; dim((c+70, -50, 0), (c+70, -50, top), '높이 %.1fcm' % (top/10), (770, 420)); dim((c-50, -62, 0), (c+50, -62, 0), '10cm', (600, 815))
mv = lambda m, z: (TR(m.translate((0, 0, z))), IV)
B, a2 = render([mv(ba, 0), mv(A_, 45), mv(B_, 170), mv(tr, 235)], (c-560, -720, 520), (c, 0, 205), 34, 895, 870, 0, q); d = ImageDraw.Draw(B); V = lambda x, y, z: (-x, z, y)
label(d, a2, V(c, -33, 175+235+4), '④ 받침', (740, 110)); label(d, a2, V(c, -20, 290), '③ 세로판 2', (740, 330)); label(d, a2, V(c-20, 0, 120), '② 세로판 1', (160, 560)); label(d, a2, V(c+30, -40, 3), '① 바닥판', (740, 800))
sheet('Sponge_Prototype.png', '스펀지 거치대 실제 출력 모습 (눕혀 뽑아 조립)', A, B, '조립한 모습', '조립 순서: 아래에서 위로 끼우고 접착')
im = Image.open('Sponge_Prototype.png'); ImageDraw.Draw(im).rectangle([1300, 10, 1800, 70], fill='#f4f6f9'); im.save('Sponge_Prototype.png')
