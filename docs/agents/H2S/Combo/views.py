from pathlib import Path
s=Path('../Obstacles/preview.py').read_text()
s=s[:s.index("render('Tote'")]+s[s.index('def chunk'):]
s=s.replace("Path('parts/","Path('../Obstacles/parts/").replace("1500,3600","900,1200").replace("if name=='Barrier'","if name in ('Barrier','LightGate')").replace("[0,2,0]","[0,1.08 if name=='LightGate' else 2,0]").replace("foot-13","foot-(8 if name=='Stand' else 13)").replace("-24,0","-20 if name=='Stand' else -24,0")
for name,scale,x,y in [('Tote',8,225,680),('Drum',7,330,730),('Cone1',8,341,705),('Barrier',6,206,656),('LightGate',7,118,610)]:
    code="render(name,0,0)"
    if name=='Barrier':code+="\nfor p in (14,122):render('Foot1',0,0,p)"
    if name=='LightGate':code+="\nfor p in (12,124):render('Stand',0,0,p)"
    t=s.replace('def chunk',code+'\ndef chunk').replace('*7+180',f'*{scale}+{x}').replace('945-t@v*7',f'{y}-t@v*{scale}').replace('Preview.png',name+'.png')
    if name=='LightGate':t=t.replace('../Obstacles/parts/','lite/')
    exec(t)

