from manifold3d import Manifold as M
import numpy as np,struct,subprocess,json,pathlib,zipfile
from collections import Counter
P=pathlib.Path
def b(x,y,z,w,h,d):return M.cube((w,h,d)).translate((x,y,z))
def cut(x,y,w,h):return b(x,y,-1,w,h,20)
def pin(x,y,z,r,h):return M.cylinder(h,r,quality=32).translate((x,y,z))
def part(label,a,x,y):
    assert len(a.decompose())==1 and a.volume()>0
    m=a.to_mesh()
    v=m.vert_properties[:,:3]
    f=m.tri_verts
    edges=Counter((i,j) for tri in f for i,j in zip(tri,np.roll(tri,-1)))
    assert all(n==1 and edges[j,i]==1 for (i,j),n in edges.items())
    assert abs(v[:,2].min())<.001
    with open(folder/(label+'.stl'),'wb') as out:
        out.write(struct.pack('<80sI',label.encode(),len(f)))
        for tri in v[f]:
            u=np.cross(tri[1]-tri[0],tri[2]-tri[0])
            assert np.linalg.norm(u)>0
            out.write(struct.pack('<12fH',*(u/np.linalg.norm(u)),*tri.flatten(),0))
    a=a.translate((x,y,0))
    l,t,_,r,k,_=a.bounding_box()
    assert l>=0 and r<=310 and t>=0 and k<=290
    for L,T,R,K in rects:assert r+6<=L or R+6<=l or k+6<=T or K+6<=t
    rects.append((l,t,r,k))
    parts.append(a)
for reset in [True,False]:
    name='01_RESET' if reset else '02_CLEAN'
    folder=P(name)
    folder.mkdir(exist_ok=True)
    parts=[];rects=[]
    w,h,d,t,s=184,280,(76 if reset else 84),.92,.82
    a=b(0,0,0,w,h,d)-b(s,s,t,w-2*s,h-2*s,d)
    for x in (144,168):a-=pin(x,263,-1,2.65,6)
    a-=cut(59,166,66,78) if reset else cut(47,163,90,84)
    for x in (40,142):a+=b(x,144,0,2,109,6)
    for y in (148,251):a+=b(0,y,0,w,1.6,5)
    part('Body',a,0,0)
    if reset:
        base=b(0,0,0,96,98,1.64)-cut(38,22,20,16)
        pad=b(0,0,0,70,70,1.64)
        for i in (-26,26):
            for j in (-26,26):
                base+=pin(48+i,49+j,1,4.5,5)
                base-=pin(48+i,49+j,-1,2.45,10)
                pad+=pin(35+i,35+j,1,2,21)
        part('Carrier',base,196,0)
        part('Push70',pad,196,110)
        for i,z in enumerate((1.16,2.12,3.08)):
            part('Tip'+str(i+1),pin(5,5,0,5,.68)+pin(5,5,.5,2,z-.5),196+i*20,192)
    else:
        bar=b(0,0,0,34,181,1.64)-cut(7,80.5,20,20)
        for y in (0,179):bar+=b(0,y,0,34,2,12)
        for x in (0,32):bar+=b(x,0,0,2,181,5)
        part('CameraBridge',bar,196,0)
    plate=M.compose(parts) if hasattr(M,'compose') else M.batch_boolean(parts,__import__('manifold3d').OpType.Add)
    assert len(plate.decompose())==len(parts)
    with open(name+'.stl','wb') as dst:
        blobs=[p.read_bytes()[84:] for p in sorted(folder.glob('*.stl'))]
        dst.write(struct.pack('<80sI',name.encode(),sum(map(len,blobs))//50))
        for a in parts:
            m=a.to_mesh()
            for tri in m.vert_properties[:,:3][m.tri_verts]:
                u=np.cross(tri[1]-tri[0],tri[2]-tri[0])
                dst.write(struct.pack('<12fH',*(u/np.linalg.norm(u)),*tri.flatten(),0))
    fp=P(name+'.stl')
    assert fp.stat().st_size==84+struct.unpack_from('<I',fp.read_bytes(),80)[0]*50
    if P('slice.flag').exists():
        folder=P('report')/name
        folder.mkdir(exist_ok=True,parents=True)
        folder.mkdir(exist_ok=True,parents=True)
        with open(folder/'log.txt','w') as log:
            subprocess.run([r'C:\Program Files\Bambu Studio\bambu-studio.exe','--load-settings','../Shell/machine.json;../Shell/process.json','--load-filaments','../Shell/filament.json','--arrange','1','--slice','0','--outputdir',str(folder),name+'.stl'],stdout=log,stderr=log)
        r=json.loads((folder/'result.json').read_text())
        print(r['error_string'],[(p['total_predication']/60) for p in r.get('sliced_plates',[])])




