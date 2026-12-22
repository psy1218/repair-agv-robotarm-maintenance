import pymupdf as f,numpy as np,zipfile,re
from pathlib import Path
d=f.open()
names=re.findall('name="(.*?)"',zipfile.ZipFile('DUAL60.3mf').read('3D/3dmodel.model').decode())
N='17304A';T='087D78';O='BD531D';G='50667B';W='FFFFFF';A='DDE8EF'
def c(s):return tuple(v/255 for v in bytes.fromhex(s))
def rect(x,y,w,h,col=A):p.draw_rect((x,y,x+w,y+h),color=None,fill=c(col))
def label(x,y,t,s=14,k=N):
 p.insert_text((x,y),t,fontname='mg',fontfile='C:/Windows/Fonts/malgun.ttf',fontsize=s,color=c(k))
def disk(x,y,r,k):p.draw_circle((x,y),r,color=None,fill=c(k))
def part(i,x,y,z,k=T):
 name=names[i-1]
 v=np.fromfile('STL/'+name+'.stl',dtype='3f4,(3,3)f4,u2',offset=84)['f1']
 sh=p.new_shape()
 for a in v[v[:,:,2].max(1)==0]:
  b=[(x+i*z,y-j*z) for i,j,_ in a]
  sh.draw_polyline(b+[b[0]])
 sh.finish(color=None,fill=c(k));sh.commit()

import json,collections
j=json.load(open('result.json'))['sliced_plates'][0]
assert collections.Counter(names)==collections.Counter(o['name'] for o in j['objects'])
assert j['total_predication']<3600
p=d.new_page(width=840,height=1130)
rect(0,0,840,1130,'EEF3F6');rect(0,0,840,104,N)
label(34,33,'RE:PAIR    /    H2S    +    DUAL60                                 MIX_ALL     +     KIT',16,'87EDDE')
label(34,78,'두 세트 공용 보강 부품    /    한 판 55개',26,W)
rect(22,122,796,454,W)
s=zipfile.ZipFile('DUAL60.3mf').read('3D/3dmodel.model').decode()
for i,tr in enumerate(re.findall('transform="(.*?)"',s)):
 x,y=map(float,tr.split()[-3:-1]);part(i+1,42+(x-35)*2,721-y*2,2)
for y,t in [(186,'H    ESP32 받침  ×4'),(231,'E    LED ×2     F    버튼 ×2'),(262,'D    카메라 ×4    G    돌기 ×3'),(307,'C    보드 모서리  ×8'),(392,'B    바닥  ×16'),(483,'A    직각  ×16')]:label(546,[177,248,308,351,420,505][[186,231,262,307,392,483].index(y)],t,16)
label(43,554,'G는 왼쪽부터 총높이 1.68 / 2.64 / 3.60 mm     ·     출력판에서 떼기 전에 분류하세요.',15,G)
rect(22,592,796,515,W)
label(42,629,'폼보드 결합 단면    /    회색은 3 mm 폼보드',21)
for x in (56,313,566):
 part(names.index('A-Corner' if x==56 else 'B-Base')+1,x,835,11)
 rect(x+15,788,159,33,A)
rect(71,650,33,120,A);rect(328,649,33,119,A);rect(533,651,33,184,A)
for x,t in [(54,'A   전면과 측면'),(310,'B   MIX 바닥 위 측판'),(531,'B   KIT 측판 안쪽 바닥')]:label(x,869,t,15)
for i,t in enumerate(['A   두 홈은 각각 3.4 mm예요. 사이 칸막이가 들어갈 곳은 측판 끝에 표시한 뒤 조금씩 파내세요.','B   바닥 가장자리를 홈에 넣어요. MIX는 위턱 자리, KIT는 측판과 닿는 바닥 끝에 여유가 필요해요.','먼저 자투리로 시험하고 접착제로 보강하세요. 이 부품은 작은 위치 고정용이라 벽 전체를 지탱하지 않아요.','H   아래로 핀이 빠지는 개방형 받침이에요. 보드 치수와 핀 간격은 고정 전에 확인하세요.','출력 설정    H2S 0.4 mm    /    Generic PLA    /    0.24 Standard    /    벽 2    /    15%    /    단색']):label(44,918+37*i,t,14,G)
p.get_pixmap(matrix=f.Matrix(1.8,1.8)).save('Guide.png')
p.get_pixmap(matrix=f.Matrix(.46,.46)).save('preview.png')


