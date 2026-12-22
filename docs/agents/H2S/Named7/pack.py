from pathlib import Path as P
import base64,json,struct,numpy as np
from manifold3d import Manifold as M
def encode(a):return base64.b64encode(a).decode()
def stl(m):
 v=m.to_mesh();f=v.vert_properties[:,:3][v.tri_verts];a=struct.pack('<80sI',b'',len(f))
 for t in f:
  n=np.cross(t[1]-t[0],t[2]-t[0]);a+=struct.pack('<12fH',*(n/np.linalg.norm(n)),*t.flatten(),0)
 return encode(a)
data={p.stem:encode(p.read_bytes()) for p in P('01_RESET').glob('*.stl')}
data['disc']=stl(M.cylinder(1,1,quality=40))
data['cube']=stl(M.cube((1,1,1)).translate((-.5,-.5,-.5)))
data['ring']=stl(M.cylinder(3,3,quality=24)-M.cylinder(5,2,quality=24).translate((0,0,-1)))
P('RESET_assembly.html').write_text(P('reset.src').read_text(encoding='utf-8-sig').replace('=DATA;','='+json.dumps(data)+';'),encoding='utf8')
