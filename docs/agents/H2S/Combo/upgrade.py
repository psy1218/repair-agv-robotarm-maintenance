from combo import *
exec(P('../Final7/generate.py').read_text().split('for reset in [True,False]:')[0])
exec(P('../Named7/named.py').read_text().split('s=open(')[0])
folder=P('lite');parts=[];rects=[]
pad=b(0,0,0,70,70,2.84)-letters('../Named7/RESET',35,35,46,.44)
for x in (9,61):
    for y in (9,61):
        pad+=pin(x,y,2,2,21)
        pad+=M.cylinder(3,4.9,1.9,32).translate((x,y,2.74))
part('Push4',pad,0,0)
core=[('LiteBridge',0,106)]+base[3:]+[('LightGate',0,180),('Stand',150,180),('Stand',175,180)]+[('Ring_42_'+str(i),110+16*i,80) for i in range(4)]
full=core+[('Push4',0,0)]
for n,ls in [('PlusCone',full+opts['Cone']),('ReusePair',core+opts['Pair']),('ReuseBox',core+opts['Box'])]:run(n,ls,'fast.json')
for size in [80,70]:
    a=np.frombuffer(P('../Obstacles/parts/Cone1.stl').read_bytes()[84:],dtype='3f4,(3,3)f4,u2').copy()
    a['f1']*=size/100
    k='Cone'+str(size)
    (folder/(k+'.stl')).write_bytes(struct.pack('<80sI',b'Cone',len(a))+a.tobytes())
    run('Reset4_Gate_'+k,full+[(k,83,0)],'fast.json')
