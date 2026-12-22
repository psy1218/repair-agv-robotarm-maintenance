import pymupdf as f,numpy as np
d=f.open()
N='17304A';T='087D78';O='BD531D';G='50667B';W='FFFFFF';A='DDE8EF'
def c(s):return tuple(v/255 for v in bytes.fromhex(s))
def rect(x,y,w,h,col=A):p.draw_rect((x,y,x+w,y+h),color=None,fill=c(col))
def label(x,y,t,s=14,k=N):
 assert f.get_text_length(t,fontname='helv',fontsize=s)<2000
 p.insert_text((x,y),t,fontname='mg',fontfile='C:/Windows/Fonts/malgun.ttf',fontsize=s,color=c(k))
def disk(x,y,r,k):p.draw_circle((x,y),r,color=None,fill=c(k))
def part(name,x,y,z,k=T):
 v=np.fromfile('STL/'+name+'.stl',dtype='3f4,(3,3)f4,u2',offset=84)['f1']
 sh=p.new_shape()
 for a in v[v[:,:,2].max(1)==0]:
  b=[(x+i*z,y-j*z) for i,j,_ in a]
  sh.draw_polyline(b+[b[0]])
 sh.finish(color=None,fill=c(k));sh.commit()
def page(i,title):
 global p
 p=d.new_page(width=800,height=1060)
 rect(0,0,800,1060,'EFF4F7');rect(0,0,800,105,N)
 label(32,31,'RE:PAIR    /    MIX_FAST                                     ASSEMBLY     0'+str(i)+'   /   02',14,'8CE0CE')
 label(32,79,title,28,W)
 for j in range(3):rect(22,121+301*j,756,287,W)
 label(30,1043,'단위 mm    /    청록색은 출력 부품, 주황색은 접촉·고정 위치    /    실물 조립 전 확인용',13,G)
def head(j,t): label(44,155+j*301,t,20)
def notes(j,*lines):
 for i,t in enumerate(lines):label(44,348+301*j+23*i,t,15,G)
def arrow(x,y):label(x,y,'→',26,O)
page(1,'설비 1    /    작은 버튼에 큰 누름판 달기')
head(0,'01   구멍이 6개인 판과 모서리가 둥근 평판을 찾아요')
part('ResetMount',85,300,1.65)
for j,w in enumerate((30,40,50)):
 x=323+132*j;part('Push'+str(w),x,300,2,T if j==1 else G);label(x,320,'Push'+str(w),13)
label(85,320,'ResetMount',13)
notes(0,'누름판은 30·40·50 중 한 장만 사용해요. 먼저 40으로 시험하고 접촉 면적이 부족하면 50을 써요.','청소용 Pad는 25·35·45예요. 자로 한 변을 재면 구분할 수 있어요.','이 버전은 누름판 뒤가 평평해요. 별도 돌기와 LED 고정판은 들어 있지 않아요.')
head(1,'02   버튼을 고정하고 위쪽만 테이프로 연결해요')
for x in (90,330,570):
 part('ResetMount',x,610,1.7)
 rect(x+50,526,26,36,N);disk(x+63,547,7,O)
 for i in range(3):rect(x+55+i*7,562,3,13,'CDAB62')
 if x>100:rect(x+25,502,76,10,'F9BB82')
 if x>400:rect(x+29,513,68,68,A);rect(x+29,502,68,17,O);label(x+40,554,'RESET',14)
arrow(246,555);arrow(486,555)
for x,t in [(93,'핀은 아래로'),(323,'받침 높이 맞춤'),(567,'윗변만 접착')]:label(x,626,t,14)
notes(1,'검은 버튼 중심을 판 중앙에 맞추고 절연 받침에 기판을 고정해요. 전선은 옆 구멍으로 넘겨요.','위쪽 받침은 폼보드 조각으로 만들어요. 누름판을 놓았을 때 버튼이 눌리지 않도록 두께를 맞춰요.','테이프를 위쪽 받침과 누름판에 걸쳐 붙여요. 아래쪽과 양옆은 움직이도록 비워 둬요.')
head(2,'03   옆에서 보고 누름판과 버튼 사이 간격을 맞춰요')
rect(333,775,12,138,T);rect(306,824,27,54,N);rect(280,836,26,29,G);rect(264,842,16,17,O)
rect(251,781,82,19,A);rect(239,795,12,113,T);rect(233,775,26,28,O)
label(75,851,'손으로 누름',16);arrow(181,857)
for i,t in enumerate(['위쪽 받침과 테이프 경첩','평판이 검은 버튼을 누르는 방향','오른쪽 세로판은 ResetMount']):label(390,800+43*i,t,16)
notes(2,'왼쪽이 로봇팔 방향이에요. 기판이나 핀이 먼저 닿으면 누름판 뒷면 중앙에 작은 절연 패드를 붙여요.','중앙과 모서리를 손으로 눌러 입력과 복귀를 확인하고, 과하게 밀리지 않게 양옆에 제한턱을 붙여요.','설비 앞면에 임시 고정해요. 바닥에서 255는 초기 자세 기준이므로 접촉 시험 후 위치를 정해요.')
page(2,'설비 2와 중앙관제    /    검사창 · 청소 도구 · LCD')
head(0,'04   검사창은 앞에, 긴 카메라 지지대는 뒤에 붙여요')
part('Window50',64,293,1.45);label(58,317,'Window50',14)
part('Camera',246,255,1.93);label(300,287,'Camera   250 × 28     /     중앙 렌즈 구멍 Ø20',14)
notes(0,'외곽 74인 프레임 중 안쪽 50을 골라요. 설비 앞에서부터 PET 필름 → 투명판 → 프레임 → 폼보드 순서예요.','폼보드 구멍 60 × 60에 맞춰 테두리만 고정해요. 카메라 렌즈는 검사창을 향하게 고정해요.','폭 250 몸체 후면에 지지대를 가로로 붙여요. 폭 200이면 중앙에 맞추고 양끝이 25씩 나와요.')
head(1,'05   손잡이의 짧고 평평한 끝을 패드 뒷면 중앙에 붙여요')
part('Grip20',91,598,3.3);rect(91,589,73,9,O);label(92,622,'Grip20',14)
part('Pad35',253,599,3);rect(272.5,531.5,66,30,O);label(262,622,'Pad35 뒷면',14)
arrow(186,554);arrow(390,554)
rect(487,493,9,105,G);rect(496,493,20,105,'F0CFA8');rect(516,493,6,105,T);rect(522,530,9,30,O);rect(531,530,99,30,T)
label(454,621,'극세사 + 스펀지',13);label(579,516,'손잡이',13)
notes(1,'Grip15·20·25 중 한 개, Pad25·35·45 중 한 장을 골라요. 주황색 접착면은 22 × 10이에요.','오른쪽은 옆모습이에요. 스펀지에 극세사를 감싸고 접착제가 검사창에 닿지 않게 해요.','가조립 후 파지와 접착 강도를 확인해요. 흔들리거나 빠지면 로봇팔에 물리지 마세요.')
head(2,'06   똑같이 생긴 LCD 받침 두 개를 나란히 세워요')
part('LCD',73,917,1.8);rect(83,901,31,3,O);label(53,833,'앞턱',14);label(220,825,'뒤',14)
rect(425,904,272,12,A);rect(443,776,235,126,N);rect(456,787,209,101,G)
label(505,846,'RE:PAIR',23,W)
for x in (471,625):rect(x,877,16,28,T)
notes(2,'왼쪽은 받침 옆모습이에요. 짧은 턱이 화면 앞쪽, 높은 삼각대가 뒤쪽이에요. 홈 폭은 19예요.','LCD 하단을 양쪽 홈에 놓고 지지봉과 리본 케이블에 닿지 않게 간격을 조절해요.','받침을 단단한 바닥판에 고정하고 뒤쪽도 지지해요. 남은 크기별 부품은 교체용이에요.')
for i,p in enumerate(d):p.get_pixmap(matrix=f.Matrix(2,2)).save('FAST'+str(i+1)+'.png')
d.save('FAST-guide.pdf',deflate=True,garbage=4)

