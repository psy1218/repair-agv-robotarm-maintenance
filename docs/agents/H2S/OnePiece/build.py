from manifold3d import Manifold as M
import numpy as np,struct,subprocess,json,pathlib
from collections import Counter
P=pathlib.Path
def b(x,y,z,w,h,d):return M.cube((w,h,d)).translate((x,y,z))
def cut(x,y,w,h):return b(x,y,-1,w,h,16)
for fast in [True,False]:
 for reset in [True,False]:
    name=('3H' if fast else '4H')+('_EQ01_RESET' if reset else '_EQ02_CLEAN')
    w,h,d,t,s=(192,280,92,.92,.86) if fast else (210,300,106,1.16,.86)
    c=w/2
    a=b(0,0,0,w,h,t)
    for x in (c-69,c+69):
        a-=M.cylinder(10,2.65,quality=40).translate((x,h-18,-1))
    # Front access and ventilation
    if reset:
        a-=cut(c-10,146,20,94)
        for x in [14,w-38]:a-=cut(x,147,24,99)
    else:a-=cut(c-50,135,100,h-148)
    for i in range(5):
        a-=cut(12+i*(w-18)/5,17,(w-18)/5-6,98 if fast else 96)
    # continuous front rim and tapered cheeks
    for x in (0,w-s):
        a+=M.hull_points([(X,Y,Z) for X in [x,x+s] for Y,Z in [(0,0),(h,0),(h,18 if fast else 25),(0,d),(12,d)]])
    a+=b(0,h-s,0,w,s,18 if fast else 25)
    a+=b(0,0,0,w,s,d)
    for x in [16,w-63]:a-=b(x,-1,19,47,4,d)
    for x in [c-53,c+51]:a+=b(x,1-0.3,0,2,h-2,5 if fast else 9)
    for y in [119,h-9]:a+=b(0,y,0,w,1.6,6)
    if not fast:
        a+=b(0,110,0,w,2,9)
    assert len(a.decompose())==1
    m=a.to_mesh()
    v=m.vert_properties[:,:3]
    f=m.tri_verts
    edges=Counter((i,j) for tri in f for i,j in zip(tri,np.roll(tri,-1)))
    assert all(n==1 and edges[j,i]==1 for (i,j),n in edges.items())
    with open(name+'.stl','wb') as out:
        out.write(struct.pack('<80sI',name.encode(),len(f)))
        for tri in v[f]:
            u=np.cross(tri[1]-tri[0],tri[2]-tri[0])
            assert np.linalg.norm(u)>0
            out.write(struct.pack('<12fH',*(u/np.linalg.norm(u)),*tri.flatten(),0))
    print(name,a.volume()*.00124,flush=True)
    if P('slice.flag').exists():
        folder=P('report')/name
        folder.mkdir(exist_ok=True,parents=True)
        with open(folder/'log.txt','w') as log:
            subprocess.run([r'C:\Program Files\Bambu Studio\bambu-studio.exe','--load-settings','../Shell/machine.json;../Shell/process.json','--load-filaments','../Shell/filament.json','--arrange','1','--slice','0','--outputdir',str(folder),name+'.stl'],stdout=log,stderr=log)
        r=json.loads((folder/'result.json').read_text())
        print(r['error_string'],[(p['total_predication']/60) for p in r.get('sliced_plates',[])])

