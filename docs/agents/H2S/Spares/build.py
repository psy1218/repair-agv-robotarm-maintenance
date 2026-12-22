from pathlib import Path
import textwrap
src=Path('../Final7/generate.py').read_text()
exec(src.split('for reset in [True,False]:')[0])
exec(P('../Named7/named.py').read_text().split('s=open(')[0])
name='Spares_ALL';folder=P('parts');folder.mkdir(exist_ok=True);rects=[];parts=[]
for n,k in enumerate('AB'):
    t=2.84 if not n else 3.8
    pad=b(0,0,0,70,70,t)-letters('../Named7/RESET',35,35,46,.44)
    base=b(0,0,0,96,98,2.84)-cut(38,22,20,16)
    for i in (-26,26):
        for j in (-26,26):
            x,y=35+i,35+j
            base+=pin(x+13,y+14,2,4.8,4)
            base-=pin(x+13,y+14,-1,[2.95,1.9][n],10)
            if n:
                pad-=pin(x,y,-1,1.75,7)
                pad-=M.cylinder(2,3.7,1.7,32).translate((x,y,0))
            else:
                pad+=pin(x,y,2,2.5,t+18)
                pad+=M.cylinder(3,5.4,2.4,32).translate((x,y,t-.1))
    part(k+'_carrier',base,n*104,0)
    part(k+'_push',pad,n*80,106)
for i,z in enumerate((1.16,2.12,3.08)):
    part('Tip'+str(i+1),pin(5,5,0,5,.68)+pin(5,5,.5,2,z-.5),160+i*18,110)
    for j in range(4):
        part(f'Stop_{6+i}_{j}',b(0,0,0,7,7,6+i),160+j*15,130+i*15)
bar=b(10,0,0,158,34,3)+b(0,12.2,0,178,9.6,3)-cut(79,7,20,20)
part('Bridge',bar,0,184)
rail=b(0,0,0,30,18,9)
for x in (5,15,25):rail-=cut(x-1.9,8,3.8,11)
clip=b(0,0,0,34.8,8,6)-cut(2, -1,30.8,7)
for j in range(2):
    part('Rail'+str(j),rail,j*40,228)
    part('Cap'+str(j),clip,80+j*45,228)
for i,d in enumerate((41,42,43,51,52,53)):
    for j in range(4):
        part(f'Ring_{d}_{j}',pin(4.5,4.5,0,4.5,3)-pin(4.5,4.5,-1,d/20,6),220+16*j,16*i)
def save(name,parts):
    folder=P('parts')
    tail=textwrap.dedent(src[src.index('    plate=M.compose'):]).replace('sum(map(len,blobs))//50','sum(len(a.to_mesh().tri_verts) for a in parts)')
    exec(tail,dict(globals(),**locals()))
save('Original_4mm_rings',parts[-24:-12])
save('Spares_ALL',parts)
save('Reuse_MIN',parts[7:24]+parts[24:36])
