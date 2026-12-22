"""Print-ready EQ-03 / EQ-04: thin shells, every part support-free. mm. Front of the machine = -y."""
import struct, sys, numpy as np
from manifold3d import Manifold as M, CrossSection as CS, JoinType
from model import box, rbox, side, text, stadium, rounded
T, F, E = .84, 1.16, .44      # wall (2 lines), flat face, engraving on a bed face

def inset(cs, d): return cs.offset(-d, JoinType.Miter, 2)
def crect(x, z, w, h): return CS.square((w, h)).translate((x, z))
def disc(x, z, r): return CS.circle(r, 64).translate((x, z))

def conveyor():
    L, D = 180, 70
    legs = sum((crect(x, 0, 12, 46)+crect(x-4, 0, 20, 5) for x in (14, L-26)), CS())
    cab = rounded(L-76, 40, 4).translate((38, 8))
    core = stadium(2.5, 42.5, L-5, 20)+legs+cab
    cleats = sum((crect(x, 62, 1.3, 1.3) for x in np.arange(18, L-16, 12.)), CS())
    ribs = sum((crect(x, 8.4, T, 54) for x in (62, 118)), CS())
    shell = (core-inset(core, T))+cleats+ribs
    panel = stadium(0, 40, L, 25)+legs+cab
    front = side(panel, 0, F)+side(shell, F-.2, D-2*F+.2)
    for x in (12.5, L-12.5): front -= side(disc(x, 52.5, 8)-disc(x, 52.5, 6.4)+disc(x, 52.5, 3), -1, 1+E)
    for x in np.linspace(38, L-38, 5): front -= side(disc(x, 56, 2), -1, 1+E)
    front -= text('EQ-03', L/2, 32, 50, 0, E)+text('RE:PAIR', L/2, 16.5, 40, 0, E)
    rear = side(panel, D-F, F)
    for x in (50, L-59): rear += box(x, D-F-4, 45, 9, 4.2, 15)   # locating blocks, inside the belt loop
    out = {'Conveyor': (front, 'front'), 'RearPanel': (rear, 'back')}
    for n, x, w, h in (('CartonA', 36, 34, 28), ('CartonB', 104, 38, 34)):
        z = 63.3
        c = box(x, 18, z, w, 34, h)-box(x+T, 18+T, z-1, w-2*T, 34-2*T, h+1-F)
        c -= box(x-1, 34.2, z+h-E, w+2, 1.6, 2)
        out[n] = (c, 'top')
    return out

def ring(w, d, z): return [(55+s*w/2, 42+t*d/2, z) for s in (-1, 1) for t in (-1, 1)]
def loft(w0, d0, z0, w1, d1, z1): return M.hull_points(np.array(ring(w0, d0, z0)+ring(w1, d1, z1), float))

def nut(x, y, z, r=9.5, h=5): return (M.cylinder(h, r, r, 6)-M.cylinder(h+2, r*.52, r*.52, 40).translate((0, 0, -1))).translate((x, y, z))

def feeder():
    W, D, H, x0, w = 110, 84, 64, 59, 42
    def body(g):
        a = rbox(g, g, -1 if g else 0, W-2*g, D-2*g, H+(1-F if g else 0), 6-g)
        skirt = M.hull(rbox(g, g, 8, W-2*g, D-2*g, .01, 6-g)+rbox(g-3, g-3, -1 if g else 0, W+6-2*g, D+6-2*g, 5+(1 if g else 0), 7-g))
        return a+skirt
    cab = body(0)-body(T)
    cab += box(6, .2, 22, 49, 1.7, H-22)                       # backing for the lettering
    cab -= text('EQ-04', 30, 45, 42, 0, .6)+text('RE:PAIR', 30, 30, 36, 0, .6)
    cab -= box(x0-.3, -6, -2, w+.6, 14, 54)                    # chute slot, open at the bottom
    cab -= box(55-24.3, 42-22.3, H-3, 48.6, 44.6, 6)           # hopper socket
    # hopper: printed rim down, only ever narrows (the flange grows at 45 degrees)
    out = box(55-24, 42-22, 59, 48, 44, 16)+loft(48, 44, 74, 114, 92, 124)+box(-2, -4, 123.99, 114, 92, 17)
    out += rbox(-5, -7, 136, 120, 98, 5, 4)+loft(56, 52, 66, 48, 44, 70)+box(27, 16, H, 56, 52, 2)
    q = 2*T
    hop = out-(box(55-24+T, 42-22+T, 50, 48-q, 44-q, 24.01)+loft(48-q, 44-q, 74, 114-q, 92-q, 124)+box(-2+T, -4+T, 123.98, 114-q, 92-q, 20))
    # removable tray of nuts that wedges in the hopper
    z = 120
    tray = box(55-53.2, 42-42.9, z, 106.4, 85.8, F)
    for j in range(4):                                          # one layer, taller toward the middle
        for i in range(5):
            x, y = 13+i*19.6+(5 if j % 2 else 0), 10+j*20.6
            tray += nut(x, y, z+F-.1, 9, 3.5+6*max(0, 1-np.hypot((x-55)/58, (y-42)/50))+(i*7+j*3) % 3*.9)
    # chute: printed front face down, open at the back and below
    sl = lambda y0, z0, y1, z1, t: CS([[(y0, z0), (y1, z1), (y1, z1-t), (y0, z0-t)][::-1]])
    along = lambda cs, x, d: M.extrude(cs, d).rotate((90, 0, 90)).translate((x, 0, 0))
    wall = CS([[(3, 0), (3, 49), (-34, 28), (-34, 0)]])
    ch = along(wall, x0, 1.24)+along(wall, x0+w-1.24, 1.24)+box(x0, -34, 0, w, F, 23)
    ch += along(sl(-34, 17, 3, 38, 1.4), x0+.5, w-1)
    # loose nuts for the chute, shown in place
    ang = float(np.degrees(np.arctan2(21, 37))); loose = {}
    for i, (x, y) in enumerate(((71, -23), (89, -17), (75, -4))):
        loose['Nut%d' % (i+1)] = (nut(0, 0, 0, 7), 'flat', lambda m, x=x, y=y: m.rotate((ang, 0, 0)).translate((x, y, 17.1+(y+34)*21/37)))
    return dict({'Cabinet': (cab, 'top'), 'Hopper': (hop, 'top'), 'NutTray': (tray, 'flat'), 'Chute': (ch, 'front')}, **loose)

TURN = {'front': (90, 0, 0), 'back': (-90, 0, 0), 'top': (180, 0, 0), 'flat': (0, 0, 0)}
def printed(p):
    m = p[0].rotate(TURN[p[1]]); b = m.bounding_box(); return m.translate((-b[0], -b[1], -b[2]))
def assembled(ps): return [p[2](p[0]) if len(p) > 2 else p[0] for p in ps.values()]
def tris(m):
    q = m.to_mesh(); return np.asarray(q.vert_properties)[:, :3][np.asarray(q.tri_verts)]
def save(name, ms):
    t = np.concatenate([tris(m) for m in ms]); n = np.cross(t[:, 1]-t[:, 0], t[:, 2]-t[:, 0])
    a = np.zeros(len(t), '3f4,(3,3)f4,u2'); a['f0'] = n/(np.linalg.norm(n, axis=1, keepdims=True)+1e-12); a['f1'] = t
    open(name, 'wb').write(struct.pack('<80sI', b'REPAIR', len(t))+a.tobytes())
PLACE = {'Conveyor': (0, 0), 'RearPanel': (0, 72), 'CartonA': (186, 98), 'CartonB': (226, 98), 'Cabinet': (186, 0),
         'Hopper': (0, 144), 'NutTray': (126, 144), 'Chute': (240, 144), 'Nut1': (240, 200), 'Nut2': (258, 200), 'Nut3': (276, 200)}
if __name__ == '__main__':
    c, f = conveyor(), feeder(); P = {n: printed(p).translate((*PLACE[n], 0)) for n, p in {**c, **f}.items()}
    for n, m in P.items():
        print(f"{n:10}", m.status(), 'bodies', len(m.decompose()), 'size', np.round(np.array(m.bounding_box()[3:])-m.bounding_box()[:3], 1), 'cm3', round(m.volume()/1000, 1))
    ns = list(P)
    for i, a in enumerate(ns):
        for b in ns[i+1:]:
            if (P[a] ^ P[b]).volume() > 0 or P[a].min_gap(P[b], 3) < 3: print('PLATE TOO CLOSE', a, b)
    A = dict(zip({**c, **f}, assembled(c)+assembled(f)))
    for grp in (c, f):
        g = list(grp)
        for i, a in enumerate(g):
            for b in g[i+1:]:
                v = (A[a] ^ A[b]).volume()
                if v > .5: print('ASSEMBLY OVERLAP', a, b, round(v, 1), 'mm3')
    save('03_CONVEYOR.stl', [P[n] for n in c]); save('04_FEEDER.stl', [P[n] for n in f]); save('03_04_ALL.stl', P.values())
