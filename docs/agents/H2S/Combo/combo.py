from pathlib import Path as P
import numpy as np,struct,subprocess,json,sys
def run(n,ls,profile='../Shell/process.json'):
    data=[]
    for k,x,y in ls:
        p=next(P('..').glob('*/parts/'+k+'.stl')) if False else P('../Spares/parts/'+k+'.stl')
        if not p.exists():p=P('lite/'+k+'.stl')
        if not p.exists():p=P('../Obstacles/parts/'+k+'.stl')
        a=np.frombuffer(p.read_bytes()[84:],dtype='3f4,(3,3)f4,u2').copy()
        a['f1']+=[x,y,0]
        data.append(a)
    a=np.concatenate(data)
    P(n+'.stl').write_bytes(struct.pack('<80sI',b'Combo',len(a))+a.tobytes())
    out=P('report')/n;out.mkdir(parents=True,exist_ok=True)
    with open(out/'log','w') as f:subprocess.run([r'C:\Program Files\Bambu Studio\bambu-studio.exe','--load-settings','../Shell/machine.json;'+profile,'--load-filaments','../Shell/filament.json','--arrange','1','--slice','0','--outputdir',str(out),n+'.stl'],stdout=f,stderr=f)
    print(n,(out/'plate_1.gcode').read_text().splitlines()[2:7:4],flush=True)
base=[('A_carrier',0,0),('A_push',105,0),('Bridge',0,106),('Rail0',0,150),('Rail1',40,150),('Cap0',80,150),('Cap1',125,150)]
opts={'Base':[],'Cone':[('Cone1',185,0)],'Pair':[('Cone1',185,0),('Cone2',185,60)],'Drum':[('Drum',185,0)],'Box':[('Tote',185,0)],'Gate':[('Barrier',0,176),('Foot1',150,176),('Foot2',185,176)]}
if __name__=='__main__':
    for k,v in opts.items():run(k,base+v)

