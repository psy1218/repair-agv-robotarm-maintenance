import sys, numpy as np, trimesh
from PIL import Image, ImageDraw, ImageFont
from embreex import rtcore_scene as rs
from embreex.mesh_construction import TriangleMesh
import model
def tris(m):
    q = m.to_mesh(); return np.asarray(q.vert_properties)[:, :3][np.asarray(q.tri_verts)].astype(float)
def shell(path):
    m = trimesh.load(path); b = max(m.split(only_watertight=False), key=lambda p: np.ptp(p.vertices[:, 1])*np.ptp(p.vertices[:, 0]))
    t = b.triangles[:, :, [0, 2, 1]]*[-1, 1, 1]; return t-[t[..., 0].min(), t[..., 1].min(), t[..., 2].min()]
def render(items, eye, target, fov, size, out, notes, seed=1):
    W, H = size; SS = int(sys.argv[2]); w, h = W*SS, H*SS
    T = np.concatenate([t+np.array(p, float) for t, p in items]); n0 = len(T)
    g = 6000.; T = np.concatenate([T, [[[-g, -g, 0], [g, -g, 0], [g, g, 0]], [[-g, -g, 0], [g, g, 0], [-g, g, 0]]]])
    N = np.cross(T[:, 1]-T[:, 0], T[:, 2]-T[:, 0]); N /= np.linalg.norm(N, axis=1, keepdims=True)+1e-12
    sc = rs.EmbreeScene(); TriangleMesh(sc, T.astype('f4'))
    eye, target = np.array(eye, float), np.array(target, float)
    f = target-eye; f /= np.linalg.norm(f); r = np.cross(f, [0, 0, 1]); r /= np.linalg.norm(r); u = np.cross(r, f)
    k = np.tan(np.radians(fov/2)); rng = np.random.default_rng(seed)
    img = np.zeros((h, w, 3)); ivory, floor = np.array([.97, .925, .81]), np.array([.50, .57, .66])
    L = np.array([-.42, -.95, .85]); L /= np.linalg.norm(L)
    for y0 in range(0, h, 100):
        yy, xx = np.mgrid[y0:min(h, y0+100), 0:w]
        d = f+((xx.ravel()+.5)/w*2-1)[:, None]*k*r+(1-(yy.ravel()+.5)/h*2)[:, None]*k*h/w*u
        d /= np.linalg.norm(d, axis=1, keepdims=True)
        res = sc.run(np.broadcast_to(eye, d.shape).astype('f4').copy(), d.astype('f4'), output=1)
        i, t = res['primID'], res['tfar']; ok = i >= 0; i = np.where(ok, i, n0)
        P, n = eye+d*t[:, None], N[i].copy(); n[(n*d).sum(1) > 0] *= -1
        P += n*.05; sky = np.zeros(len(P)); sun = np.zeros(len(P))
        for s in range(20):
            v = rng.normal(size=P.shape); v /= np.linalg.norm(v, axis=1, keepdims=True); v += n*1.001; v /= np.linalg.norm(v, axis=1, keepdims=True)
            sky += (sc.run(P.astype('f4'), v.astype('f4'), query='OCCLUDED') < 0)/20
        for s in range(6):
            v = L+rng.normal(size=P.shape)*.07; v /= np.linalg.norm(v, axis=1, keepdims=True)
            sun += (sc.run(P.astype('f4'), v.astype('f4'), query='OCCLUDED') < 0)*np.clip((n*v).sum(1), 0, 1)/6
        base = np.where((i < n0)[:, None], ivory, floor)
        c = base*(.14+.56*sky[:, None]*np.array([.95, 1, 1.06])+.66*sun[:, None]*np.array([1.05, 1, .93]))
        img[yy.ravel(), xx.ravel()] = c
    img = np.clip(img, 0, 1)**(1/1.5)
    im = Image.fromarray((img.reshape(H, SS, W, SS, 3).mean((1, 3))*255).astype('u1')); dr = ImageDraw.Draw(im)
    def project(p):
        q = np.array(p, float)-eye; z = q@f; return (W/2*(1+q@r/z/k), H/2*(1-q@u/z/k*W/H))
    for p, s, sz, bold in notes:
        ft = ImageFont.truetype('malgunbd.ttf' if bold else 'malgun.ttf', sz); x, y = p if len(p) == 2 else project(p)
        dr.text((x, y), s, font=ft, fill='#14233c', anchor='mm')
    im.save(out)
if __name__ == '__main__':
    c, e = tris(model.conveyor()), tris(model.feeder())
    if sys.argv[1] == 'concept': render([(c, (0, 0, 0)), (e, (235, 0, 0))], (30, -620, 330), (174, 20, 58), 34, (1600, 950), 'Concept.png',
           [((530, 830), 'EQ-03  컨베이어', 34, 1), ((530, 880), '180 × 76 × 97 mm', 25, 0),
            ((1240, 800), 'EQ-04  부품 공급기', 34, 1), ((1240, 850), '120 × 125 × 141 mm', 25, 0)])
    if sys.argv[1] != 'lineup': sys.exit()
    a, b = shell('../Named7/01_RESET.stl'), shell('../Named7/02_CLEAN.stl')
    render([(a, (0, 0, 0)), (b, (225, 0, 0)), (c, (455, 0, 0)), (e, (685, 0, 0))], (400, -1500, 480), (400, 20, 115), 34, (1800, 850), 'Lineup.png',
           [((92, -60, 0), 'EQ-01 RESET', 30, 1), ((317, -60, 0), 'EQ-02 CLEAN', 30, 1), ((545, -60, 0), 'EQ-03 컨베이어', 30, 1), ((740, -60, 0), 'EQ-04 부품 공급기', 30, 1)])
