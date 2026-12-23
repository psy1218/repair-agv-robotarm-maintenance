"""Floor in centimetres, as the AGV reports it: (0, 0) is the parked AGV, +x is forward, +y is to its left.

The layouts were agreed with the driving side on 12-24. Its list called them 2 and 3; here they are 1 and 2. Only the drawing and the mock robot use them:
the real AGV keeps its own places and plans its own way.
"""
from functools import lru_cache
from heapq import heappop, heappush
from math import atan2, ceil, cos, degrees, hypot, radians, sin

WIDE, DEEP = 20, 10  # Drawn size of a machine and of an obstacle.
STOP, ZONE, LANE = 27, 55, 28  # Final stop and docking zone in front of a machine, and the width of that zone.
CLEAR, STEP = 28, 5  # Mock route: distance kept from everything, and grid.


def scene(number, name, size, first, second, third, fourth, way=()):
    """Machines as (x, y) of the middle of the front and the heading of the AGV that stands before it.

    Machines 3 and 4 are models without any signal, given as (x, y) of the front. Their places are not measured yet.
    way is the agreed way from machine 1 to 2, when it is not the shortest one.
    size is the drawn part of the floor: x_min, y_min, x_max, y_max."""
    places = {"EQ-01": first, "EQ-02": second}
    return dict(number=number, name=name, size=size, goals=("EQ-01", "EQ-02"), fronts={k: v[:2] for k, v in places.items()},
                heads={k: v[2] for k, v in places.items()}, others={"3": third, "4": fourth}, way=way)


SCENES = (scene(1, "설비 2 · 오른쪽 100cm", (-20, -125, 140, 35), (100, 0, 0), (100, -100, 0),
                (100, -33), (100, -67)),
          scene(2, "설비 2 · 왼쪽 80cm", (-25, -45, 155, 105), (130, 0, 0), (0, 80, 180),
                (65, 40), (130, 40), ((103, 60), (85, 80))))  # Between 3 and 4, then around the outside of 3.


def stop(number, key, ahead=STOP):
    """Where the AGV stands at HOME or in front of a machine."""
    if key == "HOME":
        return 0, 0
    (x, y), head = SCENES[number]["fronts"][key], SCENES[number]["heads"][key]
    return {0: (x-ahead, y), -90: (x, y+ahead), 180: (x+ahead, y)}[head]


def facing(number, key):
    """Heading of the AGV while it stands there."""
    return 0.0 if key == "HOME" else float(SCENES[number]["heads"][key])


def body(number, key):
    """(x, y, dx, dy) of a machine."""
    (x, y), head = SCENES[number]["fronts"][key], SCENES[number]["heads"][key]
    return {0: (x, y-WIDE/2, DEEP, WIDE), -90: (x-WIDE/2, y-DEEP, WIDE, DEEP), 180: (x-DEEP, y-WIDE/2, DEEP, WIDE)}[head]


def lane(number, key):
    """(x, y, dx, dy) of the docking zone in front of a machine."""
    (x, y), head = SCENES[number]["fronts"][key], SCENES[number]["heads"][key]
    return {0: (x-ZONE, y-LANE/2, ZONE, LANE), -90: (x-LANE/2, y, LANE, ZONE), 180: (x, y-LANE/2, ZONE, LANE)}[head]


def solids(number):
    """(x, y, dx, dy) of everything that stands on the floor."""
    s = SCENES[number]
    return [body(number, key) for key in s["fronts"]] + [(x, y-WIDE/2, DEEP, WIDE) for x, y in s["others"].values()]


def room(x, y, boxes):
    return min(hypot(max(a-x, 0, x-a-dx), max(b-y, 0, y-b-dy)) for a, b, dx, dy in boxes)


def clear(a, b, boxes):
    count = max(1, ceil(hypot(b[0]-a[0], b[1]-a[1])/2))
    return all(room(a[0]+(b[0]-a[0])*i/count, a[1]+(b[1]-a[1])*i/count, boxes) >= CLEAR-1 for i in range(count+1))


@lru_cache(maxsize=64)
def route(number, start, goal):
    """Expected way as corner points, or None. start is HOME, a machine or an (x, y) position."""
    boxes = solids(number)
    first = [start if isinstance(start, tuple) else stop(number, start)]
    x, y = stop(number, "EQ-01")
    if SCENES[number]["way"] and goal == "EQ-02" and hypot(first[0][0]-x, first[0][1]-y) < 8:
        return (first[0], *SCENES[number]["way"], stop(number, goal))
    for key in SCENES[number]["fronts"]:
        x, y = stop(number, key)
        if hypot(first[0][0]-x, first[0][1]-y) < 8:
            first.append(stop(number, key, ZONE))  # Backs out of the docking zone first.
    last = [stop(number, goal)] if goal == "HOME" else [stop(number, goal, ZONE), stop(number, goal)]
    a, b = first[-1], last[0]
    x0, y0, x1, y1 = SCENES[number]["size"]
    cells = [(x, y) for x in range(0, x1-9, STEP) for y in range(y0+10, y1-9, STEP) if room(x, y, boxes) >= CLEAR]
    near = lambda p: min(cells, key=lambda c: hypot(c[0]-p[0], c[1]-p[1]))
    free, begin, end = set(cells), near(a), near(b)
    cost, came, heap = {begin: 0}, {}, [(0, begin)]
    while heap:
        done, here = heappop(heap)
        if here == end:
            break
        if done > cost[here]:
            continue
        for dx in (-STEP, 0, STEP):
            for dy in (-STEP, 0, STEP):
                cell = here[0]+dx, here[1]+dy
                total = done+hypot(dx, dy)
                if cell in free and total < cost.get(cell, 1e9):
                    cost[cell], came[cell] = total, here
                    heappush(heap, (total, cell))
    if end not in cost:
        return None
    line = [end]
    while line[-1] != begin:
        line.append(came[line[-1]])
    line = [a]+line[::-1]+[b]
    short = [line[0]]
    while short[-1] != line[-1]:
        at = line.index(short[-1])
        # The farthest point in a straight free line, so that the grid does not show.
        short.append(next((p for p in reversed(line[at+1:]) if clear(short[-1], p, boxes)), line[at+1]))
    return tuple(first[:-1]+short+last[1:])


def reading(data):
    """x, y and heading or None. Raises ValueError for anything that is not a position on a small floor."""
    values = [data.get("x_cm"), data.get("y_cm"), data.get("heading_deg", 0)]
    if values[2] is None:
        values[2] = 0
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not abs(v) <= 1000 for v in values):
        raise ValueError("sensor_data needs numbers x_cm and y_cm")
    return float(values[0]), float(values[1]), float(values[2]) if data.get("heading_deg") is not None else None


def drive(position, points, step, end=0.0):
    """Mock robot only: moves along points, removing the ones it has reached. Straight back keeps the heading."""
    x, y, heading = position
    while points and step > 0:
        dx, dy = points[0][0]-x, points[0][1]-y
        left = hypot(dx, dy)
        back = (heading == 0 and dx < 0 and abs(dy) < .01 or heading == -90 and dy > 0 and abs(dx) < .01
                or heading == 180 and dx > 0 and abs(dy) < .01)
        if left > .01 and not back:
            heading = round(degrees(atan2(dy, dx)), 1)
        if left > step:
            return x+dx/left*step, y+dy/left*step, heading
        x, y = map(float, points.pop(0))
        step -= left
    return x, y, heading if points else end


def corners(x, y, heading, long=22, wide=15):
    """Outline of the vehicle on the floor. Display size only."""
    c, s = cos(radians(heading)), sin(radians(heading))
    return [(x+a*c-b*s, y+a*s+b*c) for a, b in
            ((-long/2, -wide/2), (long*.3, -wide/2), (long/2, 0), (long*.3, wide/2), (-long/2, wide/2))]
