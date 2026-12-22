s=open('../OnePiece/build.py').read()
s=s[:s.index('    w,h,d')] + """
    w,h,d,t,s=(184,276,78,.92,.86) if fast else (200,300,98,1.16,.86)
    c=w/2
    a=b(0,0,0,w,h,d)-b(s,s,t,w-2*s,h-2*s,d)
    for x in (w-48,w-24):a-=M.cylinder(10,2.65,quality=40).translate((x,h-17,-1))
    if reset:a-=cut(c-10,170,20,38)
    else:a-=cut(c-45,164,90,84)
    for x in (c-51,c+49):a+=b(x,0,0,2,h,6)
    for y in (157,252):a+=b(0,y,0,w,2,6)
""" + s[s.index('    assert len'):]
exec(s)
