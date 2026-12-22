from manifold3d import CrossSection as CS
def letters(file,x,y,width,depth):
    arr=np.loadtxt(file+'.txt')
    pts=arr[:,:2]
    pts=(pts-(pts.max(0)+pts.min(0))/2)*(-width/np.ptp(pts[:,0]))+[x,y]
    loops=np.split(pts,np.where(arr[:,2]==0)[0][1:])
    assert CS(loops).area()>70;return M.extrude(CS(loops),depth+1).translate((0,0,-1))
s=open('../Final7/generate.py').read().replace("    part('Body'", "    a-=letters('REPAIR',92,48,72,.2)\n    a-=letters('EQ-01' if reset else 'EQ-02',34,263,44,.2)\n    part('Body'").replace("        part('Push70'", "        pad-=letters('RESET',35,35,48,.44)\n        part('Push70'")
exec(s)



