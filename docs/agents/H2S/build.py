"""RE:PAIR H2S / mm. Python 3.12 + manifold3d 4, numpy, pymupdf.
Run in a fresh output folder. No device access."""
from pathlib import Path
from manifold3d import Manifold as M, CrossSection as CS
import numpy as np, struct, json, zipfile, math
from collections import Counter
import pymupdf as pdf
root=Path(__file__).resolve().parent
out=root/'STL'
out.mkdir(exist_ok=True)
def box(x,y,w,h,z=0,d=3):
    return M.cube((w,h,d)).translate((x,y,z))
def hole(x,y,r):
    return M.cylinder(20,r,quality=48).translate((x,y,-1))
def slot(x,y,w,h):
    return box(x,y,w,h,-1,20)
def poly(points,t):
    return M.extrude(CS([points]),t)
def roundplate(w,h,r=5,t=3):
    return M.hull_points([(x+r*math.cos(a),y+r*math.sin(a),z) for x in (r,w-r) for y in (r,h-r) for a in np.arange(24)*np.pi/12 for z in (0,t)])
parts={}
def add(name,q,m):
    assert m.volume()>0 and len(m.decompose())==1,name
    v=m.to_mesh()
    p=v.vert_properties[:,:3].astype(float)
    f=v.tri_verts.astype(int)
    edges=Counter((int(a),int(b)) for t in f for a,b in zip(t,np.roll(t,-1)))
    assert all(n==1 and edges[b,a]==1 for (a,b),n in edges.items()),name
    dim=p.max(0)-p.min(0)
    assert (dim<=[320,300,320]).all() and abs(p[:,2].min())<1e-5
    with (out/(name+'.stl')).open('wb') as s:
        s.write(struct.pack('<80sI',name.encode(),len(f)))
        for tri in p[f]:
            a,b,c=tri
            n=np.cross(b-a,c-a)
            assert np.linalg.norm(n)>1e-7,name
            s.write(struct.pack('<12fH',*(n/np.linalg.norm(n)),*tri.flatten(),0))
    parts[name]=(q,m,p,f)
    print(name,q,dim.round(2),round(m.volume()/1000,1))
# Console. Separate feet printed on their sides. Back of display leans 17 degrees.
base=roundplate(230,165)
for x in (67,157):
    for y in (89,135):base-=slot(x,y,6,17)
for x in range(79,156,11):base-=slot(x,97,5,36)
add('C1_base',1,base)
foot=poly([(0,0),(135,0),(135,8),(80,8),(68,97),(57,97),(30,9),(6,9),(6,19),(0,19)],12)
foot-=poly([(50,14),(69,14),(62,53)],14)
add('C2_support',2,foot)
# Stations: facade and base. Front print XY translates to assembly XZ
face=box(0,0,306,250)-slot(154,73,140,104)
for x in range(21,102,12):
    for y in (22,165):face-=slot(x,y,5,63)
for y in (25,225):face-=hole(136,y,2.8)
for y in (9,230):
    for x in (16,115,270):face-=slot(x,y,17,4)
add('E1_front',2,face)
floor=box(0,0,250,150)
for x in (51,77,171,197):
    for y in (42,99):floor-=slot(x,y,4,17)
add('E2_floor',2,floor)
# side depth 147, front/rear flanges, topology symmetric
side=box(0,0,306,147)+box(0,0,306,3,0,15)+box(0,144,306,3,0,15)
for x in (22,119,216):side-=slot(x,21,68,105)
add('E3_side',4,side)
reset=roundplate(158,106,t=4)-slot(101,43,10,20)
for x in (53,101):
    for y in (18,81):reset-=slot(x,y,4,8)
add('R1_reset',1,reset)
add('R2_paddle',1,roundplate(36,58,5,2))
add('W1_window',1,roundplate(158,106,t=4)-slot(49,23,60,60))
cam=box(0,0,250,54)-hole(125,27,10)
for x in (97,149):cam-=slot(x,10,4,34)
add('W2_camera',1,cam)
add('D1_guide',4,box(0,0,98.49,21,0,3)+box(0,0,98.49,3,0,21))
add('T1_fit',1,box(0,0,60,25)-hole(10,12,2.8)-slot(23,4,4,17)-hole(44,12,10))
# Structured 3MF plates. Objects are separate and use translation only
plates=[['T1_fit'],['C1_base','C2_support','C2_support'],['R1_reset','W1_window','W2_camera','R2_paddle'],['E1_front'],['E2_floor'],['E3_side','E3_side'],['D1_guide']*4]
coords=[[(0,0)],[(0,0),(0,175),(146,175)],[(0,0),(164,0),(0,116),(260,116)],[(0,0)],[(0,0)],[(0,0),(0,155)],[(0,0),(0,32),(0,64),(0,96)]]
reps=[1,1,1,2,2,2,1]
assert Counter(k for a,n in zip(plates,reps) for k in a*n)==Counter({k:v[0] for k,v in parts.items()})
def model(i,items,loc):
    res=build=''
    boxes=[]
    for j,(k,(x,y)) in enumerate(zip(items,loc),1):
        q,m,p,f=parts[k]
        w,h,_=np.ptp(p,axis=0)
        assert all(x>=r+5 or y>=t+5 or x+w+5<=l or y+h+5<=b for l,b,r,t in boxes)
        boxes.append((x,y,x+w,y+h))
        vs=''.join('<vertex x="%g" y="%g" z="%g"/>'%tuple(t) for t in p)
        fs=''.join('<triangle v1="%d" v2="%d" v3="%d"/>'%tuple(t) for t in f)
        res+=f'<object id="{j}" type="model" name="{k}"><mesh><vertices>{vs}</vertices><triangles>{fs}</triangles></mesh></object>'
        build+=f'<item objectid="{j}" transform="1 0 0 0 1 0 0 0 1 {x+8} {y+8} 0"/>'
    assert max(t[2] for t in boxes)<=324 and max(t[3] for t in boxes)<=304
    with zipfile.ZipFile(root/f'P{i}_x{reps[i]}.3mf','w',8) as z:
        z.writestr('[Content_Types].xml','<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>')
        z.writestr('_rels/.rels','<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')
        z.writestr('3D/3dmodel.model',f'<model unit="millimeter" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02"><resources>{res}</resources><build>{build}</build></model>')
for i,pl in enumerate(plates):model(i,pl,coords[i])
# Render the actual meshes and illustrative purchased components with a depth buffer.
navy='243952'; pale='dfebfa'; blue='1674e3'; red='f34837'; teal='05a98d'
def scene(i):
    s=[]
    def put(k,c,xyz,axis=(0,1,2)):
        m=parts[k][1] if isinstance(k,str) else k
        t=m.to_mesh()
        s.append((t.vert_properties[:,axis].astype(float)+xyz,t.tri_verts,c))
    def panel(k,c,x,y,z):put(k,c,(x,y,z),(0,2,1))
    if i==0:
        put('C1_base',navy,(0,0,0))
        for x in (28,190):put('C2_support',teal,(x,8,3),(2,0,1))
        for x,y,w,h,d,c in [(15,0,200,119,12,navy),(23,-1,184,102,1,'112437'),(32,-2,72,6,1,teal),(32,-2,82,29,1,'355976'),(117,-2,82,29,1,'355976'),(32,-2,167,10,1,'29425e')]:
            z={15:0,23:8,32:96,117:52}[x] if h!=10 else 32
            if h==29:z=52
            put(box(x,y,w,d,z,h).rotate((-17,0,0)),c,(0,26,13))
        put(box(70,92,90,60,3,26),navy,(0,0,0))
    else:
        c=red if i==1 else blue
        put('E2_floor',navy,(0,0,0))
        put('E1_front',pale,(0,0,3),(1,2,0))
        put('E3_side',navy,(0,3,3),(2,1,0))
        put(parts['E3_side'][1].mirror((0,0,1)),navy,(250,3,3),(2,1,0))
        panel('R1_reset' if i==1 else 'W1_window',c,46,-5,202)
        if i==1:
            panel('R2_paddle',navy,107,-14,226)
        else:
            panel('W2_camera',navy,0,150,228)
            panel(box(0,0,60,60,0,1),'a8dcef',95,-6,225)
        for x in (25,225):panel(M.cylinder(4,2.6,quality=24),teal,(x),-1,139)
        for sign in (1,-1):
            rail=parts['D1_guide'][1].rotate((0,0,-66.0375))
            if sign==-1:rail=rail.mirror((1,0,0))
            put(rail,navy,(125+sign*110,-50,0))
    return s
def render(i,rear=False):
    a=math.radians(152 if rear else 28)
    b=math.radians(23 if i==0 else 16)
    right=np.array([math.cos(a),math.sin(a),0])
    depth=np.array([math.sin(a)*math.cos(b),-math.cos(a)*math.cos(b),math.sin(b)])
    mat=np.array([right,np.cross(right,depth),depth]).T
    s=[(p@mat,f,c) for p,f,c in scene(i)]
    pts=np.vstack([p for p,f,c in s])
    scale=840/max(np.ptp(pts,axis=0)[:2])
    z=np.full((900,900),-1e6)
    img=np.full((900,900,3),[241,245,250],np.uint8)
    for p,f,c in s:
        p=(p-(pts.min(0)+pts.max(0))/2)*scale+[450,450,0]
        for A,B,C in p[f]:
            U,V=B-A,C-A
            n=np.cross(U,V)
            if abs(n[2])<1e-7:continue
            n*=np.sign(n[2])/np.linalg.norm(n)
            x,y,_=np.min([A,B,C],axis=0).astype(int)
            X,Y,_=np.max([A,B,C],axis=0).astype(int)+1
            j,k=np.mgrid[y:Y,x:X]
            h=k-A[0];l=j-A[1]
            det=U[0]*V[1]-U[1]*V[0]
            u=(h*V[1]-l*V[0])/det
            v=(l*U[0]-h*U[1])/det
            val=A[2]+u*U[2]+v*V[2]
            mask=(u>=-1e-7)&(v>=-1e-7)&(u+v<=1.0000001)&(val>z[y:Y,x:X])
            z[y:Y,x:X][mask]=val[mask]
            img[y:Y,x:X][mask]=np.clip(np.array(list(bytes.fromhex(c)))*(.72+.38*n@[-.28,-.62,.69]),0,255)
    return pdf.Pixmap(pdf.csRGB,900,900,img.tobytes(),False).tobytes('png')
doc=pdf.open()
def rgb(c):return tuple(x/255 for x in bytes.fromhex(c))
font='C:/Windows/Fonts/malgun.ttf'
kr=pdf.Font(fontfile=font)
def text(x,y,t,size=12,c=navy,ko=True):
    if ko:
        page.insert_font(fontname='Malgun',fontfile=font)
        size=min(size,(810-x)/kr.text_length(t,fontsize=1))
    page.insert_text((x,y),t,fontname='Malgun' if ko else 'hebo',fontsize=size,color=rgb(c))
def title(num,head,c):
    global page
    page=doc.new_page(width=842,height=595)
    page.draw_rect((0,0,842,7),fill=rgb(c),color=None)
    text(36,38,'RE:PAIR    /    H2S     +     PROTOTYPE    01',12,c,False)
    text(36,82,head,25)
    text(36,571,'FABRICATION    /    mm      +      HARDWARE NOT TESTED',10,navy,False)
    text(770,571,'%02d / 05'%num,10,navy,False)
names=['CONTROL   /   중앙관제','EQ-01   /   물리 RESET','EQ-02   /   검사창 CLEAN']
title(1,'RE:PAIR    세 장치 제작 가이드',teal)
for i,c in enumerate((teal,red,blue)):
    x=32+263*i
    page.insert_image((x,110,x+248,358),stream=render(i))
    text(x,385,names[i],14,c)
    text(x,410,['230 x 165   /   LCD + Pi 5','250 x 150 x 309   /   E201','250 x 150 x 309   /   E202'][i],12,navy,False)
for j,t in enumerate(['표시한 치수는 받침 또는 본체 기준입니다. 화면과 전자부품, 필름 및 색상은 배치 예시입니다.',
'먼저 P0 시험편을 출력하세요. 시간에 따라 P3~P5 외함을 3 mm 판재로 대체할 수 있습니다.',
'각 파일은 출력 형상만 담았습니다. 조립도에 보이는 전자부품은 별도 준비하고 접합부는 접착합니다.']):
    text(35,462+27*j,t,13)
for i,(c,lines) in enumerate([(teal,[
'P1  /  C1 바닥 1개 + C2 지지대 2개',
'바닥 230 × 165. 통풍구가 뒤로 가게 둡니다.',
'C2의 135 mm 긴 변이 바닥에 닿게 세우고',
'낮은 턱을 앞쪽에 둡니다. 앞끝은 8 mm 뒤로,',
'왼쪽 모서리는 각각 x=28, 190에 가조립합니다.',
'화면 하단을 받치는 평평한 폭은 24 mm입니다.',
'실제 LCD 폭과 케이스 두께, 단자 위치에 맞춰',
'간격을 옮기고 두 지지대를 바닥에 접착합니다.',
'화면 뒷면을 탈착 테이프로 고정합니다.',
'Pi 5는 절연 케이스에 넣고 바닥 뒤쪽 슬롯에',
'벨크로 끈으로 고정합니다. 통풍구와 포트,',
'화면 케이블 간섭을 확인하세요. 후면 자리가',
'부족하면 Pi를 옆에 두세요. 화면은 예시입니다.']),
(red,[
'P2  /  R1 모듈판 + R2 누름판',
'R1의 10 × 20 배선 구멍이 오른쪽입니다.',
'중심에 순간 버튼 모듈을 절연 지지대와',
'탈착 테이프로 고정하고 배선을 뒤로 뺍니다.',
'R2는 폭 36, 높이 58입니다. 버튼이 중앙 뒤에',
'오도록 놓고 위쪽을 테이프 경첩으로 고정합니다.',
'위쪽 받침은 버튼 높이에 맞춰 별도 재단합니다.',
'좌우에 얇은 완충재를 대고 유격을 조절하세요.',
'누르지 않을 때 스위치가 해제되는지 확인합니다.',
'손으로 눌러 단일 입력과 복귀를 반복 확인하고',
'버튼이 눌린 채 남으면 조립을 수정합니다.',
'고장 입력과 허가 입력은 뒷면에 별도 설치합니다.',
'교육용 모형 전용입니다. 안전장치에 연결 금지.']),
(blue,[
'P2  /  W1 창판 + W2 후면 카메라판',
'W1 개구는 60 × 60입니다. 투명판 약 90 × 90을',
'앞에 놓고 바깥 가장자리만 테이프로 고정합니다.',
'휘는 필름 뒤에는 단단한 투명판을 덧댑니다.',
'W2의 20 mm 구멍이 창 중심과 같은 높이에 오게',
'양쪽 측판 뒤 플랜지에 탈착 테이프로 고정합니다.',
'Camera V3는 렌즈가 앞쪽을 보게 뒤에 설치합니다.',
'절연 스페이서와 끈으로 가장자리만 지지하고',
'렌즈, 리본 및 회로 소자에 힘을 주지 마세요.',
'초점 및 시야가 맞지 않으면 별도 받침으로 옮겨',
'거리와 배경을 먼저 시험합니다. Pi까지 리본 길이와',
'커넥터를 확인하세요. 청소 전후 영상 비교는 별도',
'구현 대상입니다. 도구로 가린 프레임은 제외합니다.'])]):
    title(i+2,names[i],c)
    page.insert_image((26,115,416,505),stream=render(i,i==2))
    text(40,526,'후면 배치  /  카메라판 중심 구멍' if i==2 else '조립 예시  /  실제 치수 확인 후 접착',12)
    for j,t in enumerate(lines):text(434,136+j*29,t,13 if j else 16,c if not j else navy)
title(5,'공통 외함과 도킹 가이드    /    출력 순서',blue)
for j,t in enumerate([
'P0 × 1    T1의 길이 60, LED 구멍 5.6, 슬롯 4 × 17, 렌즈 구멍 20을 확인합니다.',
'P1 × 1    관제대      P2 × 1    두 설비의 교체 부품      P6 × 1    좌우 가이드 총 4개',
'P3 × 2    E1 앞판 250 × 306      P4 × 2    E2 바닥 250 × 150      P5 × 2    E3 측판 총 4개',
'각 3MF는 한 판입니다. H2S, mm, 100%로 불러와 베드 안쪽에 정렬하고 슬라이스를 확인합니다.',
'설비마다 E2 위 앞 가장자리에 E1을 세웁니다. 큰 구멍이 위, 통풍구가 아래입니다.',
'E3 두 개는 두 긴 턱이 앞뒤로 오도록 세우고 턱을 안으로 향하게 해 E1 뒤에 붙입니다.',
'바닥과 측판도 직각으로 접착합니다. 위와 뒤는 개방합니다. 바닥은 작업대에 고정합니다.',
'ESP32는 절연 받침 위에 두고 E2 슬롯에 끈으로 고정합니다. USB는 뒤로 빼고 LED는 앞판에 맞춥니다.',
'R1 또는 W1 양옆 뒤쪽에 탈착 테이프를 붙여 앞판 중앙에 고정합니다. 바닥에서 중심 225~255로',
'가조정합니다. 최종 높이와 접촉 돌출량은 별도 측정합니다. 135 mm는 도킹 목표가 아닙니다.',
'P6 가이드는 수직 벽을 안으로, 넓은 발을 밖으로 둡니다. 벽 사이 입구 300, 안쪽 220, 깊이 90을',
'후보로 두고 바닥에 임시 고정합니다. 정지 블록 위치는 미정입니다. 시간 경과만으로 구동 금지.',
'빠른 제작은 P3~P5를 3 mm 폼보드로 대체하고 모서리를 보강합니다. 측판은 147 × 306입니다.',
'앞판 개구는 왼쪽 73, 앞판 아래 154부터 폭 104 × 높이 140입니다. 후면에 W2 고정용 턱을 붙입니다.'
]):text(36,125+j*30,t,12.2)
doc.subset_fonts()
doc.save(root/'Guide.pdf',garbage=4,deflate=True)
doc[0].get_pixmap(matrix=pdf.Matrix(1.6,1.6)).save(root/'Overview.png')

