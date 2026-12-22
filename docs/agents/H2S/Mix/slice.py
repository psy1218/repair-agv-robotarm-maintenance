import json,subprocess,pathlib
B=pathlib.Path('C:/Program Files/Bambu Studio')
def profile(group,name):
    files={p.stem:p for p in (B/'resources/profiles/BBL'/group).rglob('*.json')}
    def load(n):
        d=json.loads(files[n].read_text(encoding='utf-8-sig'))
        for ref in d.pop('include',[]): d.update({k:v for k,v in load(ref).items() if k not in ('name','instantiation','type','from')})
        parent=d.pop('inherits',None)
        return dict(load(parent),**d) if parent else d
    d=load(name)
    d[{'machine':'printer_settings_id','process':'print_settings_id','filament':'filament_settings_id'}[group]]=[name] if group=='filament' else name
    if group=='machine':d['curr_bed_type']='Textured PEI Plate'
    if group=='process':d.update(wall_loops='2',sparse_infill_density='15%')
    pathlib.Path(group+'.json').write_text(json.dumps(d))
profile('machine','Bambu Lab H2S 0.4 nozzle')
profile('process','0.24mm Standard @BBL H2S')
profile('filament','Generic PLA @BBL H2S')
p=subprocess.run([str(B/'bambu-studio.exe'),'--load-settings','machine.json;process.json','--load-filaments','filament.json','--slice','0',__import__('sys').argv[1]],creationflags=0x8000000,capture_output=True,timeout=55)
print(p.returncode,p.stdout[-200:],p.stderr[-200:])



