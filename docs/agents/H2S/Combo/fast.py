from combo import *
exec(P('../Final7/generate.py').read_text().split('for reset in [True,False]:')[0])
folder=P('lite');folder.mkdir(exist_ok=True);parts=[];rects=[]
a=b(0,58,0,136,18,2.16)+b(8,21,0,120,6,2.16)
for x in (8,120):a+=b(x,0,0,8,82,2.16)+b(x-1,5,0,10,2,2.16)
for x in range(24,120,16):a-=b(-3,-7,-1,6,14,5).rotate((0,0,-30)).translate((x,67,0))
part('LightGate',a,0,0)
part('Stand',b(0,0,0,16,40,5)-cut(3.6,18.6,8.8,2.8),150,0)
p=json.load(open('../Shell/process.json'))
p.update(layer_height='0.28',top_shell_layers='3',bottom_shell_layers='2',top_shell_thickness='0.8',sparse_infill_density='12%')
P('fast.json').write_text(json.dumps(p))
rings=[('Ring_52_'+str(i),110+16*i,80) for i in range(4)]
gate=[('LightGate',0,180),('Stand',150,180),('Stand',175,180)]
run('Quick',base+rings+gate,'fast.json')
run('OriginalFast',base+opts['Gate'],'fast.json')
bar=b(10,0,0,158,34,3)+b(0,12.2,0,178,9.6,3)-cut(79,7,20,20)
for x in (16,43,111,138):bar-=cut(x,5,24,24)
part('LiteBridge',bar,0,100)
base[2]=('LiteBridge',0,106)
run('Recommended',base+rings+gate,'fast.json')
run('LiteCone',base+rings+opts['Cone'],'fast.json')
