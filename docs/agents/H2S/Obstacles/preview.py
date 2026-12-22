import struct,zlib,numpy as np
from pathlib import Path
h,w=1500,3600
img=np.full((h,w,3),[230,237,242],dtype=np.uint8)
depth=np.full((h,w),-9999.)
def render(name,x,y,foot=None):
    tr=np.frombuffer(Path('parts/'+name+'.stl').read_bytes()[84:],dtype='3f4,(3,3)f4,u2')['f1'].astype(float)
    if name=='Barrier':tr=tr[:,:,[0,2,1]]*[1,-1,1]+[0,2,0]
    if foot is not None:tr+=[foot-13,-24,0]
    tr+= [x,y,0]
    u=np.array([.94,.342,0])
    d=np.array([.342,-.94,.49]);d/=np.linalg.norm(d)
    v=np.cross(d,u)
    for t in tr:
        n=np.cross(t[1]-t[0],t[2]-t[0]);n/=np.linalg.norm(n)
        if n@d<=0:continue
        X,Y,Z=t@u*7+180,945-t@v*7,t@d
        l,r=max(0,int(min(X))),min(w,int(max(X))+1)
        a,b=max(0,int(min(Y))),min(h,int(max(Y))+1)
        if l>=r or a>=b:continue
        j,i=np.mgrid[a:b,l:r]
        q=np.linalg.solve(np.array([X,Y,[1]*3]),np.stack((i,j,np.ones_like(i))).reshape(3,-1))
        z=(Z@q).reshape(i.shape)
        m=(q.min(axis=0).reshape(i.shape)>=-1e-6)&(z>depth[a:b,l:r])
        depth[a:b,l:r][m]=z[m]
        img[a:b,l:r][m]=np.clip(np.array([255,242,211])*(.62+.35*(n@[-.38,-.55,.75]))+.06*t[:,2].mean(),0,255)
render('Tote',0,0)
render('Drum',111,0)
render('Cone1',198,0)
render('Cone2',258,0)
render('Barrier',355,22)
for p in [14,122]:render('Foot1',355,22,p)
def chunk(k,data):return struct.pack('>I',len(data))+k+data+struct.pack('>I',zlib.crc32(k+data))
img=img.reshape(h//3,3,w//3,3,3).mean((1,3)).astype('uint8')
Path('Preview.png').write_bytes(bytes.fromhex('89504e470d0a1a0a')+chunk(b'IHDR',struct.pack('>2I5B',w//3,h//3,8,2,0,0,0))+chunk(b'IDAT',zlib.compress(b''.join(bytes(1)+row.tobytes() for row in img)))+chunk(b'IEND',b''))

