from pathlib import Path
import struct,json,zipfile,math
import numpy as np
from manifold3d import Manifold as M,CrossSection as CS
from collections import Counter
root=Path(__file__).resolve().parent
out=root/'STL'
out.mkdir(exist_ok=True)
def box(x,y,w,h,z=0,d=3):
    return M.cube((w,h,d)).translate((x,y,z))
def hole(x,y,r):
    return M.cylinder(20,r,quality=48).translate((x,y,-1))
def slot(x,y,w,h):
    return box(x,y,w,h,-1,20)
def poly(points,t):
    return M.extrude(CS([points]),t)
def roundplate(w,h,r=5,t=3):
    return M.hull_points([(x+r*math.cos(a),y+r*math.sin(a),z) for x in (r,w-r) for y in (r,h-r) for a in np.arange(24)*np.pi/12 for z in (0,t)])
parts={}
def add(name,q,m):
    assert m.volume()>0 and len(m.decompose())==1,name
    v=m.to_mesh()
    p=v.vert_properties[:,:3].astype(float)
    f=v.tri_verts.astype(int)
    edges=Counter((int(a),int(b)) for t in f for a,b in zip(t,np.roll(t,-1)))
    assert all(n==1 and edges[b,a]==1 for (a,b),n in edges.items()),name
    dim=p.max(0)-p.min(0)
    assert (dim<=[320,300,320]).all() and abs(p[:,2].min())<1e-5
    with (out/(name+'.stl')).open('wb') as s:
        s.write(struct.pack('<80sI',name.encode(),len(f)))
        for tri in p[f]:
            a,b,c=tri
            n=np.cross(b-a,c-a)
            assert np.linalg.norm(n)>1e-7,name
            s.write(struct.pack('<12fH',*(n/np.linalg.norm(n)),*tri.flatten(),0))
    parts[name]=(q,m,p,f)
    print(name,q,dim.round(2),round(m.volume()/1000,1))
items=[]
coords=[]
def put(name,m,x,y):
    if name not in parts:add(name,1,m)
    items.append(name)
    coords.append((x+13,y+46))

# H2S dual add-on, dimensions mm
g=3.4
t=1.2
b=t+g
h=b+t
corner=poly([(0,0),(12,0),(12,t),(t,t),(t,b),(12,b),(12,h),(h,h),(h,12),(b,12),(b,h),(t,h),(t,12),(0,12)],4.32)
# outer jaw along vertical side

base=poly([(0,0),(13,0),(13,t),(t,t),(t,b),(13,b),(13,h),(t,h),(t,13),(0,13)],4.32)
for i in range(16):
 x=45+22*(i%4)+130*((i%8)//4);y=50+22*(i//8)
 put('A-Corner',corner,x,y)
 put('B-Base',base,x,y+44)
# 2 corner fences per breadboard
clip=poly([(0,0),(16,0),(16,2),(2,2),(2,12),(0,12) ],4.32)
for i in range(8):put('C-Board',clip,45+22*(i%4)+130*(i//4),139)
# adhesive L bracket
brace=poly([(0,0),(12,0),(12,2.4),(2.4,2.4),(2.4,12),(0,12) ],4.32)
for i in range(4):put('D-Camera',brace,59+21*(i%2)+130*(i//2),159)
led=roundplate(38,15,2,1.2)-hole(8,7.5,2.7)-hole(30,7.5,2.7)
# open bottom cradle, ID 16
tray=box(0,0,19,22,0,1.2)-slot(4,2,11,16)
for x in (0,17.5):tray+=box(x,0,1.5,22,0,3.6)
tray+=box(0,20.5,19,1.5,0,3.6)
for i in range(2):
 for j in range(2):put('E-LED',led,36+45*j+130*i,181)
 put('F-Button',tray,127+130*i,181)
for i,z in enumerate([1.68,2.64,3.6]):
 m=M.cylinder(.96,5,quality=32)+M.cylinder(z,2,quality=32)
 put('G-Tip'+str(i+1),m,106+17*i,161)
 put('G-Tip'+str(i+1),m,236+17*i,161)
# ESP32 adapter for insulated carrier, tie slots
esp=roundplate(56,35,2,1.2)-slot(3,2,50,31)
for x in (5,46):esp+=box(x,10,5,15,0,1.2)+box(0 if x==5 else 49,15,7,5,0,1.2)
for i in range(4):put('H-ESP32',esp,24+64*(i%2)+130*(i//2),211)
assert len(items)==60

def model(i,items,loc):
    res=build=''
    boxes=[]
    for j,(k,(x,y)) in enumerate(zip(items,loc),1):
        q,m,p,f=parts[k]
        w,h,_=np.ptp(p,axis=0)
        assert all(x>=r+5 or y>=t+5 or x+w+5<=l or y+h+5<=b for l,b,r,t in boxes)
        boxes.append((x,y,x+w,y+h))
        vs=''.join('<vertex x="%g" y="%g" z="%g"/>'%tuple(t) for t in p)
        fs=''.join('<triangle v1="%d" v2="%d" v3="%d"/>'%tuple(t) for t in f)
        res+=f'<object id="{j}" type="model" name="{k}"><mesh><vertices>{vs}</vertices><triangles>{fs}</triangles></mesh></object>'
        build+=f'<item objectid="{j}" transform="1 0 0 0 1 0 0 0 1 {x+8} {y+8} 0"/>'
    assert max(t[2] for t in boxes)<=324 and max(t[3] for t in boxes)<=304
    with zipfile.ZipFile(root/(title+'.3mf'),'w',8) as z:
        z.writestr('[Content_Types].xml','<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>')
        z.writestr('_rels/.rels','<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')
        z.writestr('3D/3dmodel.model',f'<model unit="millimeter" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02"><resources>{res}</resources><build>{build}</build></model>')
for title,n in [('PAIR60',len(items))]:
    model(0,items[:n],[(x-8,y-8) for x,y in coords[:n]])
    data=bytearray()
    for name,(x,y) in zip(items[:n],coords[:n]):
        st=bytearray((out/(name+'.stl')).read_bytes()[84:])
        for i in range(0,len(st),50):
            for j in (12,24,36):
                a,c=struct.unpack_from('<ff',st,i+j)
                struct.pack_into('<ff',st,i+j,a+x,c+y)
        data+=st
    (root/(title+'.stl')).write_bytes(struct.pack('<80sI',title.encode(),len(data)//50)+data)


