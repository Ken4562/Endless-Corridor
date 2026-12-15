"""依樓層深度放置怪物、Boss、商店 / 事件房、房間變異規則，以及房間清空後的獎勵。"""
import math

from boss import boss_for_depth
from config import TILE, BOSS_EVERY, VARIANT_MIN_DEPTH, VARIANT_CHANCE
from dungeon import CRATE, FLOOR
from events import EVENT_KINDS
from items import HealthPotion, ManaPotion, Gold, ShopItem, Merchant
from monsters import Goblin, Slime, Orc, SkeletonArcher, Ogre
from weapons import WEAPON_TYPES, roll_tier

# (類別, 最早出現的樓層, 權重)
MONSTER_TABLE = [
    (Goblin, 1, 40),
    (Slime, 1, 25),
    (SkeletonArcher, 1, 20),
    (Orc, 2, 25),
    (Ogre, 3, 8),
]


def weighted_choice(rng, table, depth):
    options = [(cls, w) for cls, min_depth, w in table if depth >= min_depth]
    roll = rng.uniform(0, sum(w for _, w in options))
    for cls, w in options:
        roll -= w
        if roll <= 0:
            return cls
    return options[-1][0]


def tile_center(c):
    return c[0] * TILE + TILE / 2, c[1] * TILE + TILE / 2


def populate(dmap, depth, rng):
    """一般樓層：回傳 (怪物串列, 每個房間是否已清空)。起始房間沒有怪物，房間越大怪越多。"""
    monsters, cleared = [], []
    for i, room in enumerate(dmap.rooms):
        if i == 0:
            cleared.append(True)
            continue
        cells = [c for c in room.cells(inset=1) if dmap.is_walkable(*c) and c != dmap.stairs]
        rng.shuffle(cells)
        count = min(len(cells), rng.randint(3, 4 + depth // 2) + room.w * room.h // 90, 10)
        for c in cells[:count]:
            cls = weighted_choice(rng, MONSTER_TABLE, depth)
            monsters.append(cls(*tile_center(c), depth=depth, room_id=i))
        cleared.append(count == 0)
    return monsters, cleared


def populate_boss(dmap, depth):
    """Boss 層：依第幾次遇到 Boss 輪流出現深淵炎魔 / 死靈法師。"""
    arena = dmap.rooms[1]
    x, y = tile_center((arena.center[0], arena.center[1] - 4))
    return [boss_for_depth(depth, BOSS_EVERY)(x, y, depth, room_id=1)], [True, False]


def spawn_monsters(dmap, room_index, n, depth, rng, monsters, avoid=None, active=False):
    """在房間裡多放 n 隻怪（限時房加量、遺物「戰利品」的代價）。avoid=(x, y) 會避開那附近 3 格。"""
    room = dmap.rooms[room_index]
    cells = [c for c in room.cells(inset=1) if dmap.is_walkable(*c) and c != dmap.stairs]
    if avoid:
        cells = [c for c in cells if math.dist(tile_center(c), avoid) > TILE * 3] or cells
    rng.shuffle(cells)
    new = []
    for c in cells[:n]:
        m = weighted_choice(rng, MONSTER_TABLE, depth)(*tile_center(c), depth=depth, room_id=room_index)
        m.active = active
        new.append(m)
    monsters.extend(new)
    return new


def claim_room(dmap, monsters, cleared):
    """挑一個不是起點、也不是傳送門所在的最小房間，清掉怪物與木箱給商店 / 事件房用。"""
    stairs_room = dmap.room_at(*dmap.stairs)
    candidates = [i for i in range(1, len(dmap.rooms)) if i != stairs_room]
    if not candidates:
        return None
    idx = min(candidates, key=lambda i: dmap.rooms[i].w * dmap.rooms[i].h)
    monsters[:] = [m for m in monsters if m.room_id != idx]
    cleared[idx] = True
    for x, y in dmap.rooms[idx].cells():
        if dmap.tiles[y][x] == CRATE:
            dmap.tiles[y][x] = FLOOR
    return idx


def setup_event(dmap, depth, rng, monsters, cleared, kind):
    """事件房（惡魔祭壇 / 賭博商人）。回傳 (房間編號, 道具串列)。"""
    idx = claim_room(dmap, monsters, cleared)
    if idx is None:
        return None, []
    cx, cy = tile_center(dmap.rooms[idx].center)
    return idx, EVENT_KINDS[kind][2](cx, cy, depth, rng)


# 房間變異規則: (名稱, 說明, 顏色)
VARIANTS = {
    "dark": ("黑暗房", "只看得到身邊一圈", (150, 140, 200)),
    "swamp": ("沼澤房", "移動變慢，怪物也變慢，但遠程怪不受影響", (110, 190, 90)),
    "mirror": ("鏡像房", "上下左右操作反轉", (120, 220, 235)),
    "timed": ("限時房", "撐過時間就算過關，不一定要全殺（怪物比較多）", (250, 175, 70)),
}


def assign_variants(dmap, depth, rng, monsters, cleared):
    """第 VARIANT_MIN_DEPTH 層起，每個還有怪的房間有 VARIANT_CHANCE 機率套上一條規則。
    限時房的怪物多 50%。回傳每個房間的規則代號（沒有就是 None）。"""
    variants = [None] * len(dmap.rooms)
    if depth < VARIANT_MIN_DEPTH:
        return variants
    for i in range(1, len(dmap.rooms)):
        if cleared[i] or rng.random() >= VARIANT_CHANCE:
            continue
        variants[i] = rng.choice(list(VARIANTS))
        if variants[i] == "timed":
            count = sum(1 for m in monsters if m.room_id == i)
            spawn_monsters(dmap, i, max(2, count // 2), depth, rng, monsters)
    return variants


def setup_shop(dmap, depth, rng, monsters, cleared):
    """挑一個房間改成商店。回傳 (商店房間編號, 道具串列)。"""
    idx = claim_room(dmap, monsters, cleared)
    if idx is None:
        return None, []
    cx, cy = tile_center(dmap.rooms[idx].center)
    weapon_cls = rng.choice(WEAPON_TYPES)
    weapon = weapon_cls(0, 0, depth, rng, tier=roll_tier(depth, rng, min_tier=1))  # 至少精良
    products = [
        ("potion_hp", 15 + 5 * depth, HealthPotion(0, 0, depth, rng)),
        ("potion_mp", 12 + 4 * depth, ManaPotion(0, 0, depth, rng)),
        ("weapon", 40 + 15 * depth + (0, 20, 50, 100)[weapon.tier], weapon),
        ("talent", 60 + 20 * depth, None),
    ]
    items = [Merchant(cx, cy - TILE * 2)]
    for i, (kind, price, product) in enumerate(products):
        items.append(ShopItem(cx + (i - 1.5) * 32, cy + TILE, depth, rng, kind, price, product))
    return idx, items


def room_reward(dmap, room_index, depth, rng):
    """一般房間清空的獎勵：一把武器或藥水，加上一些金幣。"""
    room = dmap.rooms[room_index]
    cx, cy = tile_center(room.center)
    if room.center == dmap.stairs:
        cy += TILE * 2  # 避免擋在傳送門上
    items = []
    roll = rng.random()
    if roll < 0.35:
        items.append(rng.choice(WEAPON_TYPES)(cx, cy, depth, rng))
    elif roll < 0.75:
        items.append(HealthPotion(cx, cy, depth, rng))
    else:
        items.append(ManaPotion(cx, cy, depth, rng))
    for _ in range(rng.randint(2, 4)):
        items.append(Gold(cx + rng.uniform(-14, 14), cy + rng.uniform(-10, 10), depth, rng))
    return items


def boss_reward(dmap, depth, rng):
    """Boss 獎勵：稀有以上的武器（第 n 隻 Boss 有 10n% 機率是傳說，最多 40%）、治療藥水、一大堆金幣。"""
    cx, cy = tile_center(dmap.stairs)
    cy += TILE * 2
    tier = 3 if rng.random() < min(0.4, 0.1 * max(1, depth // BOSS_EVERY)) else 2
    items = [rng.choice(WEAPON_TYPES)(cx - 16, cy, depth, rng, tier=tier),
             HealthPotion(cx + 16, cy, depth, rng)]
    for _ in range(12):
        items.append(Gold(cx + rng.uniform(-30, 30), cy + rng.uniform(-14, 20), depth, rng))
    return items
