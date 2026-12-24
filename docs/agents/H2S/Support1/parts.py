"""Add-on parts for the printed Named7 bodies. mm. Axes: x width, h height, d depth behind the front face."""
import numpy as np, trimesh
from manifold3d import Manifold as M, CrossSection as CS
def box(x, h, d, w, t, q): return M.cube((w, t, q)).translate((x, h, d))
def tall(cs, h0, h1): return M.extrude(cs, h1-h0).rotate((-90, 0, 0)).scale((1, 1, -1)).translate((0, h0, 0))
def rect(x, d, w, q): return CS.square((w, q)).translate((x, d))
def bar(a, b, t):
    a, b = np.array(a, float), np.array(b, float); u = (b-a)/np.linalg.norm(b-a); n = np.array([-u[1], u[0]])*t/2
    return CS([[a-n, b-n, b+n, a+n]])

BACK = .92+1.64      # back of the RESET plate, which is taped INSIDE the front panel
def brace():
    """Truss between the side walls, d = 0 on the plate back. Extruded along h, prints without support.
    All three contacts share one plane, so it also fits the 2.84 mm plate: push in until it touches, then glue."""
    x0, x1 = 1.2, 182.8
    p = rect(x0, 6, x1-x0, 3)+rect(x0, 28, x1-x0, 3)
    xs = np.linspace(x0+2, x1-2, 9)
    for i in range(8): p += bar((xs[i], 7.5 if i % 2 else 29.5), (xs[i+1], 29.5 if i % 2 else 7.5), 2.4)
    for x, w in ((76, 32), (46, 11), (127, 11)): p += rect(x, 0, w, 7)
    for x in (128, 158):                                     # wire hooks on the LED side
        p += (CS.circle(6, 48)-CS.circle(4.2, 48)-rect(-1.5, 0, 3, 9)).translate((x, 36.4))
    a = tall(p, 198, 214)
    for x in (x0, x1-2.4): a += box(x, 198, 6, 2.4, 40, 40)
    return a

CX, CH = 92, 205                                             # camera centre
SLOT = 75                                                    # rail slot used, depth of the bridge centre
def holder():
    """Glued on the solid middle (44 mm) of the 178 mm bridge. 26 mm pocket for a 25 x 24..25 mm board."""
    a = box(-21, -17, 0, 42, 34, 5)-box(-13, -13, -1, 26, 26, 9)-box(-9.4, -30, -1, 18.8, 30, 9)
    prof = CS([[(-15.8, 2.4), (15.8, 2.4), (14.2, 4.1), (14.2, 6), (-14.2, 6), (-14.2, 4.1)]])
    for x in (-12.8, 9.4): a -= box(x, 12, 1.2, 3.4, 6, 9)      # grooves so the lid pads can pass the top rim
    return a-tall(prof, -14.4, 20)
def lid():
    prof = CS([[(-15.25, 2.6), (15.25, 2.6), (13.65, 4.2), (13.65, 5), (-13.65, 5), (-13.65, 4.2)]])
    a = tall(prof, -14, 17)-box(-9.8, -20, 0, 19.6, 30, 9)
    for x in (-12.4, 9.8): a += box(x, -11, 1.5, 2.6, 22, 1.3)
    return a+box(-8, 16.9, 2.6, 16, 4, 2.4)
def wedge():
    """Takes up the 0.8 mm play between the 3 mm bridge and the 3.8 mm rail slot."""
    return M.extrude(CS([[(0, 0), (.45, 0), (1.15, 12), (3, 12), (3, 15), (0, 15)]]), 7)

def camera():
    pcb = box(-12.5, -12.5, 0, 25, 25, 1.1)
    for x in (-10.5, 10.5):
        for h in (-9.5, 3): pcb -= M.cylinder(4, 1.1, 1.1, 24).translate((x, h, -1))
    return dict(pcb=pcb, black=box(-5.5, -5, -4.5, 11, 11, 4.6)+M.cylinder(3, 3.4, 3.4, 40).translate((0, .5, -7))+box(-9, -11.5, 1, 18, 5, 2.6),
                ribbon=box(-8, -60, 2, 16, 50, .35))
def load(p):
    m = trimesh.load(p); m.apply_translation([-m.bounds[0][0], -m.bounds[0][1], -m.bounds[0][2]]); return m
def solid(m):
    from manifold3d import Mesh
    return M(Mesh(np.asarray(m.vertices, 'f4'), np.asarray(m.faces, 'u4')))
def tris(m): q = m.to_mesh(); return np.asarray(q.vert_properties)[:, :3][np.asarray(q.tri_verts)].astype(float)
D = '../Named7/'
def reset():
    body = solid(load(D+'01_RESET/Body.stl')); car = solid(load(D+'01_RESET/Carrier.stl')).translate((44, 156, .92))
    push = solid(load(D+'01_RESET/Push70.stl')).translate((57, 170, -6.9))
    btn = box(84.5, 192, -.6, 15, 20, 1.5)+box(89, 202, -4.1, 6, 6, 3.6)
    return body, car, push, btn
def clean():
    body = solid(load(D+'02_CLEAN/Body.stl')); L = '../Combo/lite/LiteBridge.stl'; R = '../Spares/parts/'
    br = solid(load(L)).translate((3, CH-17, SLOT-1.5))
    side = lambda m, x: m.rotate((0, -90, 0)).translate((x, 0, 0))   # (depth, h, thick) -> (x, h, d)
    turn = lambda m: M.compose([m]) if 0 else m.transform(np.array([[0,0,1,0],[0,1,0,0],[1,0,0,0]], float)).scale((1,1,1))
    rail, cap = solid(load(R+'Rail0.stl')), solid(load(R+'Cap0.stl'))
    rails = [turn(rail).translate((x, 192.2, 50)) for x in (.92, 174.08)]
    caps = [turn(cap).translate((x, 204.3, 47.6)) for x in (2.4, 175.6)]
    return body, br, rails, caps
if __name__ == '__main__':
    r, (body, car, push, btn) = brace().translate((0, 0, BACK)), reset()
    for n, m in (('brace', r), ('holder', holder()), ('lid', lid()), ('wedge', wedge())): print(n, m.status(), len(m.decompose()), np.round(np.array(m.bounding_box()), 1), 'g', round(m.volume()/1000*1.24, 1))
    X = lambda n, a, b: print(n, 'overlap', round((a ^ b).volume(), 2), 'gap', round(a.min_gap(b, 20), 2))
    for n, m in (('body', body), ('carrier', car), ('push', push), ('pressed', push.translate((0, 0, 3)))): X('brace/'+n, r, m)
    b, br, rails, caps = clean(); at = lambda m: m.translate((CX, CH, SLOT+1.5)); c = camera()
    for n, x, y in (('body/bridge', b, br), ('rail/bridge', rails[0], br), ('rail2/bridge', rails[1], br), ('body/rail', b, rails[0]), ('body/rail2', b, rails[1]), ('cap/rail', caps[0], rails[0]), ('cap/bridge', caps[0], br), ('holder/bridge', at(holder()), br), ('lens/bridge', at(c['black']), br),
                    ('holder/lid', holder(), lid()), ('holder/pcb', holder(), c['pcb']), ('lid/pcb', lid(), c['pcb']), ('lid/conn', lid(), c['black']), ('holder/conn', holder(), c['black']), ('holder/ribbon', holder(), c['ribbon'])): X(n, x, y)
