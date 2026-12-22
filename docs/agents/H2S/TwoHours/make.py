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

# Back of the paddle faces up on the bed. 4 mm contact boss.
put('Push50',roundplate(50,50,4,1.92)+M.cylinder(2.4,2,quality=32).translate((25,25,1.92)),86,0)
m=roundplate(74,74,3,1.68)-slot(29,10,16,12)
for x in (20,51):
    for y in (9,54):m-=slot(x,y,3,11)
for x in (5,56):m-=slot(x,19,13,36)
put('ResetMount',m,5,0)
put('Window50',roundplate(74,74,3,1.68)-slot(12,12,50,50),145,0)
for j in range(2):
    put('LEDpair',roundplate(46,20,3,1.92)-hole(12,10,2.7)-hole(34,10,2.7),228,27*j)
put('Pad35',roundplate(35,35,3,1.44),279,0)
put('Grip20',box(0,0,22,3,0,10)+box(1,3,20,33,0,10)-slot(4,6,14,26),282,43)
foot=poly([(0,0),(100,0),(100,6),(69,6),(50,66),(43,66),(24,7),(5,7),(5,16),(0,16)],5)
foot-=poly([(30,5),(64,5),(46,54)],10)
for x in (0,106):put('LCD',foot,x,81)

cam=box(0,0,190,32,0,1.92)-hole(95,16,10)
for x in (74,112):cam-=slot(x,5,4,22)
for x in (10,124):cam-=slot(x,5,56,22)
put('Camera190',cam,6,155)
rail=box(0,0,98.49,12,0,1.2)+box(0,0,98.49,1.44,0,12)
for x in (8,114):
    for y in (196,215):put('Guide',rail,x,y)
reps=[1]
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
for title,n in [('KIT',len(items)),('CORE',len(items)-4)]:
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

