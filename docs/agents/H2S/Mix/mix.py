from pathlib import Path
import struct,json,zipfile,math
import numpy as np
from manifold3d import Manifold as M,CrossSection as CS
from collections import Counter
root=Path(__file__).resolve().parent
out=root/'STL'
out.mkdir(exist_ok=True)
b=(root.parent/'build.py').read_text(encoding='utf-8-sig')
exec(b[b.index('def box'):b.index('# Console.')])
items=[]
coords=[]
def put(name,m,x,y):
    if name not in parts:add(name,1,m)
    items.append(name)
    coords.append((x+13,y+19))
for j,d in enumerate((40,50,60)):
    k=(74-d)/2
    put('Window'+str(d),roundplate(74,74,3,1.44)-slot(k,k,d,d),80*j,0)
m=roundplate(74,74,3,1.68)-slot(57,25,8,24)-slot(9,25,8,24)
for x in (21,50):
    for y in (7,56):m-=slot(x,y,3,11)
put('ResetMount',m,240,0)
foot=poly([(0,0),(100,0),(100,6),(69,6),(50,66),(43,66),(24,7),(5,7),(5,16),(0,16)],7)
foot-=poly([(32,7),(62,7),(46,50)],10)
for x in (0,106):put('LCD',foot,x,81)
for j,w in enumerate((15,20,25)):
    m=box(-11,0,22,3,0,10)+box(-w/2,3,w,33,0,10)-slot(-w/2+3,6,w-6,26)
    put('Grip'+str(w),m.translate((max(22,w)/2,0,0)),214+j*33,90)
for j,w in enumerate((30,40,50)):
    put('Push'+str(w),roundplate(w,w,4,1.44),[0,36,82][j],154)
    put('Pad'+str(w-5),roundplate(w-5,w-5,3,1.44),[145,176,217][j],154)
cam=box(0,0,250,28,0,1.92)-hole(125,14,10)
for x in (98,148):cam-=slot(x,4,4,20)
for x in (15,160):cam-=slot(x,6,75,16)
put('Camera',cam,30,210)
rail=box(0,0,98.49,12,0,1.44)+box(0,0,98.49,1.68,0,14.4)
for x in (48,158):
    for y in (244,262):put('Guide',rail,x,y)
reps=[1]
for title,n in [('MIX_ALL',len(items)),('MIX_FAST',len(items)-4)]:
    exec(b[b.index('def model('):b.index('for i,pl in enumerate(plates)')].replace("f'P{i}_x{reps[i]}.3mf'","(title+'.3mf')"))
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
