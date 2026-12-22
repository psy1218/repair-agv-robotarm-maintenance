import subprocess as s,os,pathlib,re
p=pathlib.Path('RESET_assembly.html')
r=s.run([r'C:\Program Files\Google\Chrome\Application\chrome.exe','--headless','--enable-unsafe-swiftshader','--use-angle=swiftshader','--user-data-dir='+__import__('tempfile').mkdtemp(),'--virtual-time-budget=1400','--dump-dom',p.resolve().as_uri()],capture_output=True,timeout=8)
print(r.returncode,re.findall(b'<title>[^<]+',r.stdout)[:1],r.stderr[-350:])

