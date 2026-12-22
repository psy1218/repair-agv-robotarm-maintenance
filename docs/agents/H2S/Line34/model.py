"""EQ-03 conveyor and EQ-04 parts feeder: concept solids, mm, assembled pose, front = -y."""
import numpy as np
from manifold3d import Manifold as M, CrossSection as CS, JoinType
from matplotlib.textpath import TextPath
from matplotlib.font_manager import FontProperties
FONT = FontProperties(family='Arial', weight='bold')

def box(x, y, z, dx, dy, dz): return M.cube((dx, dy, dz)).translate((x, y, z))
def rounded(w, h, r): return CS.square((w-2*r, h-2*r)).translate((r, r)).offset(r, JoinType.Round, 2, 64)
def rbox(x, y, z, dx, dy, dz, r): return M.extrude(rounded(dx, dy, r), dz).translate((x, y, z))
def side(cs, y, depth):
    """Extrude an x-z profile along +y."""
    return M.extrude(cs, depth).rotate((90, 0, 0)).translate((0, y+depth, 0))
def text(s, cx, cz, width, y, depth=.8):
    polys = [p[:-1] if np.allclose(p[0], p[-1]) else p for p in TextPath((0, 0), s, size=20, prop=FONT).to_polygons()]
    lo, hi = np.min([p.min(0) for p in polys], 0), np.max([p.max(0) for p in polys], 0)
    k = width/(hi-lo)[0]
    cs = CS([(p-(lo+hi)/2)[::-1]*k+[cx, cz] for p in polys])
    return side(cs, y-1, depth+1)
def stadium(x, z, w, h): return rounded(w, h, h/2-.01).translate((x, z))
def hexnut(x, y, z, r=6, tilt=(0, 0, 0)):
    return (M.cylinder(5, r, r, 6)-M.cylinder(7, r*.5, r*.5, 32).translate((0, 0, -1))).rotate(tilt).translate((x, y, z))

def conveyor():
    L, D = 180, 70
    a = side(stadium(3, 43, L-6, 20), 3, D-6)                       # belt
    for x in np.arange(16, L-14, 9.): a -= box(x, 6, 62.2, 1.4, D-12, 3)   # belt slats
    rail = stadium(0, 40, L, 25)
    for y in (0, D-5): a += side(rail, y, 5)
    for x in (12.5, L-12.5):                                         # roller caps
        a -= side(CS.circle(7.5, 64).translate((x, 52.5)), -1, 2)
        a += side(CS.circle(3.5, 64).translate((x, 52.5)), 0, 3)
    for x in np.linspace(38, L-38, 5):
        a -= side(CS.circle(2, 32).translate((x, 59)), -1, 1.8)
    for x in (14, L-26):                                             # legs and feet
        for y in (0, D-10): a += box(x, y, 0, 12, 10, 46)
        a += box(x, 0, 12, 12, D, 7) + rbox(x-4, -3, 0, 20, D+6, 4, 3)
    a += rbox(38, 2, 8, L-76, D-4, 36, 4)                            # drive cabinet
    a -= text('EQ-03', L/2, 27, 50, 2) + text('RE:PAIR', L/2, 14.5, 34, 2)
    for x, y, w, h in ((34, 19, 34, 28), (104, 17, 38, 34)):         # cartons
        c = rbox(x, y, 62, w, 34, h+1, 1.5)
        c -= box(x-1, y+16.4, 62+h+.2, w+2, 1.2, 2)
        c -= box(x+w/2-7, y-1, 62+h*.45, 14, 1.8, 6)
        a += c
    return a

def feeder():
    W, D = 110, 84
    a = rbox(0, 0, 0, W, D, 64, 6) - box(-1, -1, 5, W+2, 1.8, 1.4)
    a += rbox(-3, -3, 0, W+6, D+6, 5, 7)
    a += rbox(27, 16, 63, 56, 52, 12, 5)                             # neck
    def frustum(g, z0, z1):
        def ring(w, d, z): return [(W/2+s*w/2, D/2+t*d/2, z) for s in (-1, 1) for t in (-1, 1)]
        return M.hull_points(np.array(ring(48-g, 44-g, z0)+ring(W+4-g, D+8-g, z1), float))
    h = frustum(0, 74, 124) + rbox(-2, -4, 124, W+4, D+8, 16, 2)
    h += rbox(-5, -7, 136, W+10, D+14, 5, 4)
    h -= frustum(6, 77, 124.01) + rbox(1, -1, 124, W-2, D+2, 30, 2)
    a += h
    a += box(0, -2, 116, W, D+4, 6)                                 # part bed inside the hopper
    rng = np.random.default_rng(4)
    for i in range(7):
        for j in range(6):
            x, y = 11+i*14.6+rng.uniform(-2, 2), 8+j*13.6+rng.uniform(-2, 2)
            lift = 12*max(0, 1-np.hypot((x-55)/60, (y-42)/50))
            a += hexnut(x, y, 121+lift, 7.6, tuple(rng.uniform(-28, 28, 3)))
    a += M.hull(box(10, 6, 120, W-20, D-12, 2)+box(40, 30, 130, 30, 24, 2))
    # outlet and chute on the right, label on the left
    x0, w = 59, 42
    a -= box(x0+3, -1, 24, w-6, 14, 28)
    prof = CS([[(12, 38), (-34, 14), (-34, 0), (-26, 0), (12, 0)]])
    wall = CS([[(3, 50), (-34, 26), (-34, 0), (3, 0)]])
    along = lambda cs, x, d: M.extrude(cs, d).rotate((90, 0, 90)).translate((x, 0, 0))
    a += along(prof, x0+2, w-4) + along(wall, x0, 3.5) + along(wall, x0+w-3.5, 3.5) + box(x0, -34, 0, w, 4, 21)
    slope = np.degrees(np.arctan2(24, 46))
    for x, y in ((71, -22), (87, -15), (75, -4)):
        a += hexnut(x, y, 38+(y-12)*24/46-.4, 6.5, (slope, 0, 0))
    a -= text('EQ-04', 30, 44, 42, 0) + text('RE:PAIR', 30, 29, 34, 0)
    for z in (13, 17.5): a -= box(12, -1, z, 36, 2, 1.8)            # vents
    return a

if __name__ == '__main__':
    for n, f in (('EQ-03', conveyor), ('EQ-04', feeder)):
        m = f(); print(n, m.status(), 'bodies', len(m.decompose()), 'bbox', np.round(m.bounding_box(), 1), 'cm3', round(m.volume()/1000))
