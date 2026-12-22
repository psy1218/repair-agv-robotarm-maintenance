from pathlib import Path
s=Path('../Obstacles/preview.py').read_text()
s=s[:s.index("render('Tote'")]+"""render('Crate',0,0)
render('Barrel',151,0)
"""+s[s.index('def chunk'):]
exec(s.replace('parts/','lite/').replace('1500,3600','1800,2700').replace('*7+180','*9+174').replace('945-t@v*7','1340-t@v*9'))
