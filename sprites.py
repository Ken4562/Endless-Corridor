"""圖片管理。

大部分圖片來自 0x72「16x16 DungeonTileset II」（CC0，assets/0x72/），
用 tile_list_v1.7 記錄的座標從大圖（atlas）切出來；
少數素材包沒有的東西（火球、彈幕、天賦星星、準心）仍用字串畫，一個字元 = 一個像素。

get(name, ...) 取圖並快取：
    flip=True    水平翻轉（角色面向左邊）
    white=True   受傷時的白色剪影
    scale=2      放大（Boss 用）
    mult=(r,g,b) 顏色相乘（Boss 第二階段變紅）
    "rot:名稱"    素材包的武器是朝上畫的，加上 rot: 會轉成朝右
"""
import math

import pygame

from config import BASE_DIR

ASSET_DIR = BASE_DIR / "assets" / "0x72"
ATLAS_FILE = ASSET_DIR / "0x72_DungeonTilesetII_v1.7.png"
TILE_LIST = ASSET_DIR / "tile_list_v1.7"

K = (24, 20, 37)  # 字串圖的外框色

STRING_SPRITES = {
    "fireball": ([
        "..oooo..",
        ".oyyyyo.",
        "oyyWWyyo",
        "oyWWWWyo",
        "oyWWWWyo",
        "oyyWWyyo",
        ".oyyyyo.",
        "..oooo..",
    ], {"o": (240, 100, 40), "y": (255, 200, 60), "W": (255, 250, 220)}),
    "orb": ([
        ".kkk.",
        "kmWmk",
        "kmmmk",
        "kmmmk",
        ".kkk.",
    ], {"m": (235, 70, 150), "W": (255, 220, 240)}),
    "talent": ([
        "....k....",
        "...kSk...",
        "kkkSWSkkk",
        "kSSWWWSSk",
        ".kSWWWSk.",
        "..kSSSk..",
        ".kSk.kSk.",
        "kk.....kk",
    ], {"W": (255, 255, 240), "S": (250, 210, 80)}),
    "crosshair": ([
        "...W...",
        "...W...",
        ".......",
        "WW.W.WW",
        ".......",
        "...W...",
        "...W...",
    ], {"W": (255, 255, 255)}),
}

_cache = {}
_atlas = None
_coords = {}


def _load_atlas():
    global _atlas
    if _atlas is None:
        _atlas = pygame.image.load(str(ATLAS_FILE))
        with open(TILE_LIST, encoding="utf-8") as f:
            for line in f:
                parts = line.split()
                if len(parts) == 5:
                    _coords[parts[0]] = tuple(int(v) for v in parts[1:])
    return _atlas


def has(name):
    _load_atlas()
    return name in _coords or name in STRING_SPRITES


def _build_string(rows, palette, tint):
    w = max(len(r) for r in rows)
    surf = pygame.Surface((w, len(rows)), pygame.SRCALPHA)
    pal = {"k": K}
    pal.update(palette)
    if tint:
        pal["S"] = tint
    for y, row in enumerate(rows):
        for x, ch in enumerate(row):
            if ch != ".":
                surf.set_at((x, y), pal[ch])
    return surf


def _base(name, tint=None):
    if name.startswith("rot:"):
        return pygame.transform.rotate(_base(name[4:]), -90)
    if name in STRING_SPRITES:
        rows, pal = STRING_SPRITES[name]
        return _build_string(rows, pal, tint)
    atlas = _load_atlas()
    return atlas.subsurface(_coords[name]).copy()


def get(name, flip=False, white=False, tint=None, scale=1, mult=None):
    key = (name, flip, white, tint, scale, mult)
    if key in _cache:
        return _cache[key]
    if flip or white or scale != 1 or mult:
        img = get(name, tint=tint)
        if scale != 1:
            img = pygame.transform.scale(img, (img.get_width() * scale, img.get_height() * scale))
        if mult:
            img = img.copy()
            img.fill(mult + (255,), special_flags=pygame.BLEND_RGBA_MULT)
        if flip:
            img = pygame.transform.flip(img, True, False)
        if white:
            img = pygame.mask.from_surface(img).to_surface(
                setcolor=(255, 255, 255, 255), unsetcolor=(0, 0, 0, 0))
    else:
        img = _base(name, tint)
    _cache[key] = img
    return img


def frame(prefix, kind, t, fps=8):
    """角色動畫：依時間 t 取 <prefix>_<kind>_anim_f0~3；沒有 run 就用 idle，都沒有就用 <prefix>_anim_f*。"""
    _load_atlas()
    i = int(t * fps) % 4
    for name in (f"{prefix}_{kind}_anim_f{i}", f"{prefix}_idle_anim_f{i}", f"{prefix}_anim_f{i}"):
        if name in _coords:
            return name
    return prefix


def shadow(w):
    key = ("shadow", w)
    if key not in _cache:
        s = pygame.Surface((w, max(3, w // 3)), pygame.SRCALPHA)
        pygame.draw.ellipse(s, (0, 0, 0, 90), s.get_rect())
        _cache[key] = s
    return _cache[key]


def rotated(img, angle):
    """武器旋轉：瞄準左邊時先上下翻轉，圖才不會倒過來。"""
    if math.cos(angle) < 0:
        img = pygame.transform.flip(img, False, True)
    return pygame.transform.rotate(img, -math.degrees(angle))
