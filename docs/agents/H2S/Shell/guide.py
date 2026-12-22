import pymupdf as f,json,zipfile,collections
for n in ['EQ1','EQ2','Door']:
 j=json.load(open(n+'.json'))['sliced_plates'][0]
 print(n,[(o['name'],o['bbox']['height']) for o in j['objects']])
 assert not j['warning_message']
d=f.open();p=d.new_page(width=900,height=770)
def r(x,y,w,h,c='F3E7CC'):p.draw_rect((x,y,x+w,y+h),fill=tuple(v/255 for v in bytes.fromhex(c)),color=(.25,.32,.36),width=.6)
def t(x,y,s,z=15):p.insert_text((x,y),s,fontname='mg',fontfile='C:/Windows/Fonts/malgun.ttf',fontsize=z,color=(.09,.2,.29))
t(33,46,'RE:PAIR     /     KIT용 반일체형 하우징',26)
t(33,78,'가로 200   ×   깊이 108   ×   높이 316 mm      |      전면을 아래로 출력     |     조립 개념도')
for x,s in [(40,'앞면   /   높이 조절'),(325,'뒷면   /   내부 배치'),(615,'열린 문   /   안쪽')]:
 t(x,121,s,17);r(x,139,200,316)
r(97,152,86,116,'E5D4AC');r(103,173,74,74);r(115,185,50,50,'FFFFFF');r(186,147,46,20)
t(116,215,'50',13);t(50,321,'중심 높이 235~255')
r(330,144,190,306,'FFFFFF');r(337,194,181,32);r(413,198,24,24,'48616B')
r(344,389,163,55,'BDE0DD');t(379,421,'브레드보드')
for y in (162,335):r(325,y,11,80,'D77B44')
for y in (160,278,396):r(525,y,90,35,'A4CBD2')
for y in (162,335):r(804,y,11,80,'D77B44')
for i in range(4):r(683,369+i*10,66,4,'FFFFFF')
t(535,217,'경첩 테이프',13);t(650,302,'주황색은 벨크로',14)
for i,s in enumerate(['1    EQ1 또는 EQ2 한 판을 선택한 다음 Door 한 판을 출력해요. 이미 뽑은 KIT 전면 부품을 재사용해요.','2    작업판 긴 쪽을 세로로 놓고, KIT 고정판 또는 창틀을 중앙에 붙여요. 양옆을 탈착 테이프로 고정해요.','3    보강대 2개는 문이 닫히는 쪽 벽 안에 붙여요. 폭 12 면이 뒤로 보이게 하고 벨크로를 붙여요.','4    문 반대쪽은 바깥에서 테이프 경첩으로 연결해요. 통풍구는 아래로, 케이블은 옆면 아래 홈으로 빼요.','5    EQ2는 남은 보강대 2개로 카메라 지지대 양끝을 받쳐요. 경첩이 리본과 간섭하지 않게 확인해요.','6    바닥을 고정하고 누름판과 창의 휨, 문 여닫기, 팔과 카메라 간섭을 시험해요. 실물 검증 전 설계예요.']):t(33,513+i*43,s)
p.get_pixmap(matrix=f.Matrix(1.5,1.5)).save('Assembly.png')
d.subset_fonts();d.save('Assembly.pdf',deflate=True,garbage=4)

