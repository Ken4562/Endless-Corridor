"""地圖資料結構與隨機地圖生成（房間 + 走廊）。

演算法：
1. 隨機挑選房間大小與位置，若與已存在的房間太近（間距 < 3 格）就丟棄重試。
2. 每放好一個新房間，就用 3 格寬的 L 形走廊把它與「上一個房間」中心相連，
   因此所有房間保證連通。
3. 額外隨機連幾條走廊，製造迴圈。
4. 起點在第一個房間，樓梯（傳送門）放在離起點最遠的房間。
5. 房間外圍一圈中屬於走廊的格子記為「門」，戰鬥時會關上。
6. 在較大的房間放幾個木箱當障礙物（讓尋路有東西可繞），放完用 BFS 檢查仍全部連通。
同一個 seed 一定產生同一張地圖。
"""
import random
from collections import deque

WALL = "#"
FLOOR = "."
STAIRS = ">"
DOOR = "+"
CRATE = "o"
WALKABLE = (FLOOR, STAIRS)


class Room:
    def __init__(self, x, y, w, h):
        self.x, self.y, self.w, self.h = x, y, w, h

    @property
    def center(self):
        return (self.x + self.w // 2, self.y + self.h // 2)

    def intersects(self, other, margin):
        return (self.x - margin < other.x + other.w and
                self.x + self.w + margin > other.x and
                self.y - margin < other.y + other.h and
                self.y + self.h + margin > other.y)

    def contains(self, tx, ty, inset=0):
        return (self.x + inset <= tx < self.x + self.w - inset and
                self.y + inset <= ty < self.y + self.h - inset)

    def cells(self, inset=0):
        return [(x, y) for y in range(self.y + inset, self.y + self.h - inset)
                for x in range(self.x + inset, self.x + self.w - inset)]

    def ring(self):
        """房間外圍一圈的格子。"""
        cells = []
        for x in range(self.x - 1, self.x + self.w + 1):
            cells += [(x, self.y - 1), (x, self.y + self.h)]
        for y in range(self.y, self.y + self.h):
            cells += [(self.x - 1, y), (self.x + self.w, y)]
        return cells

    def to_list(self):
        return [self.x, self.y, self.w, self.h]


class DungeonMap:
    def __init__(self, width, height):
        self.width = width
        self.height = height
        self.tiles = [[WALL] * width for _ in range(height)]
        self.rooms = []
        self.doors = []     # doors[i] = 第 i 個房間的門格子
        self.stairs = None
        self.version = 0    # 地圖改變（開關門）時 +1，讓畫面知道要重畫

    def in_bounds(self, x, y):
        return 0 <= x < self.width and 0 <= y < self.height

    def tile(self, x, y):
        return self.tiles[y][x] if self.in_bounds(x, y) else WALL

    def is_walkable(self, x, y):
        return self.in_bounds(x, y) and self.tiles[y][x] in WALKABLE

    def is_opaque(self, x, y):
        return not self.is_walkable(x, y)

    def room_at(self, tx, ty, inset=0):
        for i, r in enumerate(self.rooms):
            if r.contains(tx, ty, inset):
                return i
        return None

    def set_doors(self, room_index, closed):
        for x, y in self.doors[room_index]:
            self.tiles[y][x] = DOOR if closed else FLOOR
        self.version += 1

    # ---- 挖掘 ----
    def carve(self, x, y):
        if 1 <= x < self.width - 1 and 1 <= y < self.height - 1:
            self.tiles[y][x] = FLOOR

    def carve_room(self, room):
        for x, y in room.cells():
            self.carve(x, y)

    def carve_h(self, x1, x2, y, width=3):
        for x in range(min(x1, x2) - 1, max(x1, x2) + 2):
            for dy in range(-(width // 2), width // 2 + 1):
                self.carve(x, y + dy)

    def carve_v(self, y1, y2, x, width=3):
        for y in range(min(y1, y2) - 1, max(y1, y2) + 2):
            for dx in range(-(width // 2), width // 2 + 1):
                self.carve(x + dx, y)

    def all_connected(self, start):
        floors = {(x, y) for y in range(self.height) for x in range(self.width)
                  if self.is_walkable(x, y)}
        seen, queue = {start}, deque([start])
        while queue:
            x, y = queue.popleft()
            for n in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if n in floors and n not in seen:
                    seen.add(n)
                    queue.append(n)
        return seen == floors

    # ---- 存檔 ----
    def to_dict(self):
        return {
            "width": self.width, "height": self.height,
            "tiles": ["".join(row) for row in self.tiles],
            "rooms": [r.to_list() for r in self.rooms],
            "doors": [[list(c) for c in d] for d in self.doors],
            "stairs": list(self.stairs),
        }

    @classmethod
    def from_dict(cls, d):
        m = cls(d["width"], d["height"])
        m.tiles = [list(row) for row in d["tiles"]]
        m.rooms = [Room(*r) for r in d["rooms"]]
        m.doors = [[tuple(c) for c in door] for door in d["doors"]]
        m.stairs = tuple(d["stairs"])
        return m


def _connect(dmap, a, b, rng):
    (x1, y1), (x2, y2) = a, b
    if rng.random() < 0.5:
        dmap.carve_h(x1, x2, y1)
        dmap.carve_v(y1, y2, x2)
    else:
        dmap.carve_v(y1, y2, x1)
        dmap.carve_h(x1, x2, y2)


def generate_boss_floor(width, height, seed):
    """Boss 層：一個小的起始房間 + 一個大競技場，傳送門在競技場中央（打倒 Boss 才開）。"""
    rng = random.Random(seed)
    dmap = DungeonMap(width, height)
    arena = Room(width // 2 - 8, height // 2 - 10, 28, 20)
    start = Room(arena.x - 22, height // 2 - 4 + rng.randint(-3, 3), 10, 8)
    for r in (start, arena):
        dmap.carve_room(r)
    _connect(dmap, start.center, arena.center, rng)
    dmap.rooms = [start, arena]
    dmap.stairs = arena.center
    dmap.tiles[arena.center[1]][arena.center[0]] = STAIRS
    dmap.doors = [[c for c in r.ring() if dmap.is_walkable(*c)] for r in dmap.rooms]
    for dx, dy in ((5, 4), (arena.w - 6, 4), (5, arena.h - 5), (arena.w - 6, arena.h - 5)):
        dmap.tiles[arena.y + dy][arena.x + dx] = CRATE  # 四根掩體
    return dmap


def generate_dungeon(width, height, seed, max_rooms=9, room_w=(12, 20), room_h=(10, 15),
                     attempts=400):
    rng = random.Random(seed)
    dmap = DungeonMap(width, height)
    rooms = []
    for _ in range(attempts):
        if len(rooms) >= max_rooms:
            break
        w = rng.randint(*room_w)
        h = rng.randint(*room_h)
        x = rng.randint(3, width - w - 3)
        y = rng.randint(3, height - h - 3)
        room = Room(x, y, w, h)
        if any(room.intersects(r, margin=4) for r in rooms):
            continue
        dmap.carve_room(room)
        if rooms:
            _connect(dmap, rooms[-1].center, room.center, rng)
        rooms.append(room)

    if len(rooms) < 4:  # 房間太少就換 seed 重來
        return generate_dungeon(width, height, seed + 7919, max_rooms, room_w, room_h, attempts)

    for _ in range(len(rooms) // 4):
        a, b = rng.sample(rooms, 2)
        _connect(dmap, a.center, b.center, rng)

    dmap.rooms = rooms
    start = rooms[0].center
    far = max(rooms[1:], key=lambda r: (r.center[0] - start[0]) ** 2 + (r.center[1] - start[1]) ** 2)
    dmap.stairs = far.center
    dmap.tiles[far.center[1]][far.center[0]] = STAIRS

    # 門：房間外圍一圈上的走廊格子
    dmap.doors = [[c for c in r.ring() if dmap.is_walkable(*c)] for r in rooms]

    # 木箱障礙物（房間越大放越多）
    for room in rooms[1:]:
        cells = [c for c in room.cells(inset=2)
                 if abs(c[0] - room.center[0]) + abs(c[1] - room.center[1]) > 2]
        for _ in range(rng.randint(2, 2 + room.w * room.h // 50)):
            x, y = rng.choice(cells)
            if dmap.tiles[y][x] != FLOOR:
                continue
            dmap.tiles[y][x] = CRATE
            if not dmap.all_connected(start):
                dmap.tiles[y][x] = FLOOR
    return dmap
