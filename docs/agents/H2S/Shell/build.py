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

import sys
t=0.82
L=316
D=108
# print front on bed; X goes from bottom to roof, Y from left to right
shell=box(0,0,L,200,0,D)-box(t,t,L-2*t,200-2*t,0.68,D)
# elongated 60x80 cutout, centered 245
shell-=slot(205,70,80,60)
for y in (158,180):shell-=hole(298,y,3.7)
# parallel stiffeners beside aperture
for y in (67,131):shell+=box(196,y,99,2,0,4)
# cable exit via side wall at rear edge
shell-=box(14,196,32,6,D-24,26)
# separate adhesive angles on door plate

door=roundplate(314,198,4,0.68)
for i in range(4):door-=slot(50+i*10,67,4,66)
door-=hole(157,175,8)
carrier=roundplate(116,86,4,0.92)-slot(28,13,60,60)
reset=roundplate(116,86,4,0.92)-slot(26,33,20,20)
strip=box(0,0,80,12,0,1.2)+box(0,0,80,1.6,0,9)
add('Angle',4,strip)
for name,obj in [('Body',shell),('Door',door),('Clean',carrier),('Reset',reset)]:add(name,1,obj)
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
    assert max(t[2] for t in boxes)<=328 and max(t[3] for t in boxes)<=304
    with zipfile.ZipFile(root/(title+'.3mf'),'w',8) as z:
        z.writestr('[Content_Types].xml','<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>')
        z.writestr('_rels/.rels','<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')
        z.writestr('3D/3dmodel.model',f'<model unit="millimeter" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02"><resources>{res}</resources><build>{build}</build></model>')

for title,ids,xy in [('EQ1',['Body','Reset'],[(12,14),(112,220)]),('EQ2',['Body','Clean'],[(12,14),(112,220)]),('Body',['Body'],[(12,60)]),('Door',['Door']+['Angle']*4,[(13,25),(30,235),(120,235),(210,235),(120,258)]),('Panels',['Clean','Reset'],[(82,53),(82,166)])]:
 model(0,ids,[(x-8,y-8) for x,y in xy])
