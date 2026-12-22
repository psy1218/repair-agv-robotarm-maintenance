from pathlib import Path
import textwrap
src=Path('../Final7/generate.py').read_text()
exec(src.split('for reset in [True,False]:')[0])
folder=P('parts');folder.mkdir(exist_ok=True);rects=[];parts=[]
a=b(1,1,0,78,54,52)
for z in [2,43,49]:a+=b(0,0,z,80,56,2.5)
for x in [3,19,39,59,75]:a+=b(x,0,0,2,56,51)
for y in [4,27,50]:a+=b(0,y,0,80,2,51)
a-=b(2.5,2.5,1.4,75,51,52)
a-=b(-1,18,34,82,20,6)
part('Tote',a,0,0)
a=pin(30,30,0,29,82)
for z in [0,24,54,79]:a+=pin(30,30,z,30,3)
a-=pin(30,30,1.4,27.6,85)
part('Drum',a,90,0)
def cone(h,r,s,z):return M.cylinder(h,r,s,48).translate((25,25,z))
a=b(0,0,0,50,50,3)+cone(71,20,5,2)
for z in [31,51]:
    r=20-(z-2)*15/71
    a+=cone(2,r+.75,r+.3,z)
a-=cone(73,18.45,18.45-73*15/71,2)
for i in range(2):part('Cone'+str(i+1),a,160+i*58,0)
a=b(0,59,0,136,33,4)
for x in (8,116):
    a+=b(x,0,0,12,101,4)
    a+=b(x-2,10,0,16,4,4)
a+=b(8,29,0,120,9,4)
for x in range(16,125,20):
    a-=b(-4,-13,-1,8,26,7).rotate((0,0,-30)).translate((x,75,0))
part('Barrier',a,0,70)
for i in range(2):
    a=b(0,0,0,26,48,10)-b(6.6,21.6,-1,12.8,4.8,12)
    part('Foot'+str(i+1),a,150+i*36,70)
def save(name,parts):
    folder=P('parts')
    tail=textwrap.dedent(src[src.index('    plate=M.compose'):]).replace('sum(map(len,blobs))//50','sum(len(a.to_mesh().tri_verts) for a in parts)')
    exec(tail,dict(globals(),**locals()))

save('Factory_ALL',parts)
save('Barrier_Kit',parts[4:])
