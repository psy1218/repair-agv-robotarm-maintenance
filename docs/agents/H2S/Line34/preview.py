import sys, numpy as np, parts
from render import render
t = lambda ms: np.concatenate([parts.tris(m) for m in ms]).astype(float)
c, f = parts.conveyor(), parts.feeder(); q = int(sys.argv[2])
if sys.argv[1] == 'assembled':
    render([(t(parts.assembled(c)), (0, 0, 0)), (t(parts.assembled(f)), (235, 0, 0))], (30, -620, 330), (174, 20, 58), 34, (1600, 950), 'Assembled.png',
           [((530, 830), 'EQ-03  컨베이어', 34, 1), ((1240, 800), 'EQ-04  부품 공급기', 34, 1)])
else:
    P = [parts.printed(p).translate((*parts.PLACE[n], 0)) for n, p in {**c, **f}.items()]
    render([(t(P), (0, 0, 0))], (150, -420, 560), (152, 112, 10), 38, (1600, 1100), 'Plate.png', [((800, 1050), '출력판 배치 (이 방향 그대로 출력)', 32, 1)])
