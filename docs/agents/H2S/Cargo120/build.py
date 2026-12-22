from pathlib import Path as P
exec(P('../Final7/generate.py').read_text().split('for reset in [True,False]:')[0])
exec(P('../Combo/combo.py').read_text().split('base=[')[0])
folder=P('lite');folder.mkdir(exist_ok=True);parts=[];rects=[]
w,h,z,r,d=119,81,108,44,124
t=.84
a=b(0,0,0,w,h,z)



for y in (0,z-11,z-3):a+=b(-.45,-.45,y,w+.9,h+.9,3)
a-=b(t,t,-1,w-2*t,h-2*t,z+2)

a+=b(0,0,0,w,h,.76)-b(5,5,-1,w-10,h-10,3)
part('Crate',a.translate((1,1,0)),0,0)
def cyl(r0,z0,height):return M.cylinder(height,r0,quality=96).translate((r+1,r+1,z0))
a=cyl(r,0,d)
for y in (0,36,d-39,d-3):a+=cyl(r+.45,y,3)
a-=cyl(r-.45,-1,d+2)
a+=cyl(r,0,.76)-cyl(r-5,-1,3)
part('Barrel',a,140,0)
run('Cargo120',[('Crate',0,0),('Barrel',140,0)],'../Combo/fast.json')



