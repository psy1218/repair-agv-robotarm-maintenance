from pathlib import Path
import struct,json,zipfile,math
import numpy as np
from manifold3d import Manifold as M,CrossSection as CS
from collections import Counter
r=Path(__file__).parent
b=(r.parent/'build.py').read_text(encoding='utf-8-sig')
s=b[b.index('def box'):b.index('# Console.')]
s=s.replace('320,300,320','320,300,320')
out=r
exec(s)
foot=poly([(0,0),(113,0),(113,6),(75,6),(57,75),(50,75),(28,7),(5,7),(5,17),(0,17)],8)
foot-=poly([(37,7),(68,7),(53,58)],10)
# triangular cutout stays clear of the base
add('LCD',2,foot)
fix=roundplate(90,90,t=1.92)
for x in (7,83):
    for y in (7,83):fix-=hole(x,y,1.9)
add('RESET',1,fix-slot(67,36,8,18)-slot(14,20,9,50)-slot(66,18,9,10)-slot(66,62,9,10))
add('PET',1,fix-slot(15,15,60,60))
add('Push',1,roundplate(36,58,t=1.92))
cam=box(0,0,250,32,0,2.4)-hole(125,16,10)
for x in (99,147):cam-=slot(x,5,4,22)
for x in (20,162):cam-=slot(x,7,68,18)
add('Camera',1,cam)
add('Rails',4,box(0,0,98.49,13,0,1.68)+box(0,0,98.49,1.92,0,16.8))
items=['LCD']*2+['RESET','PET','Push','Camera']+['Rails']*4
coords=[(44,39),(171,39),(44,123),(141,123),(238,123),(44,222),(44,262),(44,282),(171,262),(171,282)]
for j,(x,y) in enumerate(coords):
    w,h,_=np.ptp(parts[items[j]][2],axis=0)
    assert x+w<325 and y+h<306
    for k,(a,c) in enumerate(coords[:j]):
        u,v,_=np.ptp(parts[items[k]][2],axis=0)
        assert x>=a+u+5 or a>=x+w+5 or y>=c+v+5 or c>=y+h+5
def plate(keep,title):
    mesh=sum([parts[items[i]][1].translate((*coords[i],0)) for i in keep],M())
    assert len(mesh.decompose())==len(keep)
    print(title,mesh.volume()/1000)
    data=bytearray()
    for i in keep:
        st=(r/(items[i]+'.stl')).read_bytes()
        for n in range(84,len(st),50):
            chunk=bytearray(st[n:n+50])
            for idx in (12,24,36):
                x,y=struct.unpack_from('<ff',chunk,idx)
                struct.pack_into('<ff',chunk,idx,x+coords[i][0],y+coords[i][1])
            data+=chunk
    (r/(title+'.stl')).write_bytes(struct.pack('<80sI',title.encode(),len(data)//50)+data)
plate(range(10),'REPAIR_ONE')
plate(range(6),'REPAIR_SHORT')

root=r
reps=[1]
exec(b[b.index('def model('):b.index('for i,pl in enumerate(plates)')].replace("f'P{i}_x{reps[i]}.3mf'","'REPAIR_ONE.3mf'"))
model(0,items,[(x-8,y-8) for x,y in coords])
