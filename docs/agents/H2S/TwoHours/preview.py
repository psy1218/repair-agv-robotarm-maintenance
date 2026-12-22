import pymupdf as pdf, runpy
a=runpy.run_path("make.py")
doc=pdf.open()
p=doc.new_page(width=800,height=640)
p.insert_text((30,32),"RE:PAIR    /    H2S      +      KIT    14 parts     /     CORE    10 parts without guides",fontsize=16)
for name,(x,y) in zip(a['items'],a['coords']):
    q,m,v,f=a['parts'][name]
    for t in v[f]:
        if t[:,2].max()<0.001:
            p.draw_polyline([(20+2.2*(x+i),668-2.2*(y+j)) for i,j,k in t],color=None,fill=(.67,.85,.9) if name!='Guide' else (.95,.8,.52))
    w,h,_=v.max(0)
    p.insert_text((20+2.2*(x+w/2)-pdf.get_text_length(name,fontsize=10)/2,671-2.2*(y+h/2)),name,fontsize=10)
p.insert_text((32,615),"Footprints in mm   /   Reference only, not to scale   /   Use one 3MF at 100%")
p.get_pixmap().save('Plate.png')
