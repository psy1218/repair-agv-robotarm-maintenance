"""Writes the print files. Open them as they are: no rotation, no support."""
import struct, numpy as np, parts as P
flat = lambda m: (lambda b: m.translate((-b[0], -b[1], -b[2])))(m.bounding_box())
def save(name, ms):
    t = np.concatenate([P.tris(m) for m in ms]); n = np.cross(t[:, 1]-t[:, 0], t[:, 2]-t[:, 0])
    a = np.zeros(len(t), '3f4,(3,3)f4,u2'); a['f0'] = n/(np.linalg.norm(n, axis=1, keepdims=True)+1e-12); a['f1'] = t
    open(name, 'wb').write(struct.pack('<80sI', b'REPAIR', len(t))+a.tobytes())
if __name__ == '__main__':
    brace = [flat(P.brace().rotate((90, 0, 0)))]
    cam = [flat(P.holder()), flat(P.lid().rotate((180, 0, 0))).translate((50, 0, 0))]+[flat(P.wedge()).translate((90+8*i, 0, 0)) for i in range(4)]
    save('RESET_Brace.stl', brace); save('CLEAN_CameraHolder.stl', cam); save('Both.stl', brace+[m.translate((0, 60, 0)) for m in cam])
