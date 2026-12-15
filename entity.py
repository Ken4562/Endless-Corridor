"""實體基底類別。

繼承架構：
    Entity                      地圖上的東西：座標、更新、繪製、存檔
    ├── Character               有 HP、會移動（含牆壁碰撞）、會受傷
    │   ├── Player              → Warrior / Mage / Rogue                （player.py）
    │   └── Monster             → Goblin / Slime / Orc / Skeleton / Ogre（monsters.py）
    ├── Item                    → Consumable / Gold / Weapon            （items.py、weapons.py）
    └── Projectile              → Arrow / Knife / Fireball / Orb        （projectiles.py）

存檔：每個子類別定義時自動登記到 ENTITY_REGISTRY，
存檔記下類別名稱，讀檔時用名稱找回正確的類別重建物件。
"""
import math

import sprites
from config import TILE

ENTITY_REGISTRY = {}


class Entity:
    name = "物件"
    sprite = None
    radius = 4          # 碰撞半徑（遊戲像素）
    is_player = False

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        ENTITY_REGISTRY[cls.__name__] = cls

    def __init__(self, x, y):
        self.x = float(x)
        self.y = float(y)
        self.dead = False

    @property
    def pos(self):
        return (self.x, self.y)

    @property
    def tile(self):
        return (int(self.x // TILE), int(self.y // TILE))

    def distance_to(self, other):
        return math.hypot(other.x - self.x, other.y - self.y)

    def angle_to(self, other):
        return math.atan2(other.y - self.y, other.x - self.x)

    def update(self, dt, game):
        pass

    def draw(self, surf, cam):
        """把 sprite 底部中央對齊座標畫出來；子類別可覆寫（多型）。"""
        img = sprites.get(self.sprite)
        surf.blit(img, (round(self.x - cam[0] - img.get_width() / 2),
                        round(self.y - cam[1] - img.get_height() + 3)))

    # ---- 存檔 ----
    def to_dict(self):
        return {"type": type(self).__name__, "x": round(self.x, 2), "y": round(self.y, 2)}

    def load_state(self, d):
        self.x, self.y = d["x"], d["y"]

    @staticmethod
    def from_dict(d):
        obj = ENTITY_REGISTRY[d["type"]](d["x"], d["y"])
        obj.load_state(d)
        return obj


class Character(Entity):
    """會移動、會戰鬥的角色。"""
    base_hp = 10
    defense = 0
    speed = 60          # 像素 / 秒
    hw, hh = 5, 4       # 碰撞框半寬、半高（腳底附近）
    radius = 6
    damage_color = (255, 255, 255)

    def __init__(self, x, y):
        super().__init__(x, y)
        self.max_hp = self.base_hp
        self.hp = self.max_hp
        self.facing = 1          # 1 朝右、-1 朝左
        self.flash = 0.0         # 受傷閃白計時
        self.anim = 0.0          # 動畫計時
        self.moving = False
        self.kvx = self.kvy = 0.0  # 擊退速度

    @property
    def is_alive(self):
        return self.hp > 0

    # ---- 戰鬥 ----
    def take_damage(self, amount, game, source=None, crit=False):
        dmg = max(1, round(amount) - self.defense)
        self.hp -= dmg
        self.flash = 0.12
        color = (255, 220, 60) if crit else self.damage_color
        game.add_text(self.x, self.y - 18, str(dmg) + ("!" if crit else ""), color)
        return dmg

    def deal_damage(self, target, amount, game, proc=True):
        """造成傷害的統一入口，子類別可覆寫（玩家加入暴擊與遺物觸發）。proc 只對玩家有意義。"""
        return target.take_damage(amount, game, source=self)

    def knockback(self, angle, force):
        self.kvx += math.cos(angle) * force
        self.kvy += math.sin(angle) * force

    def heal(self, amount):
        before = self.hp
        self.hp = min(self.max_hp, self.hp + amount)
        return self.hp - before

    # ---- 移動與碰撞 ----
    def collides_at(self, x, y, dmap):
        left = int((x - self.hw) // TILE)
        right = int((x + self.hw - 0.01) // TILE)
        top = int((y - self.hh) // TILE)
        bottom = int((y + self.hh - 0.01) // TILE)
        for ty in range(top, bottom + 1):
            for tx in range(left, right + 1):
                if not dmap.is_walkable(tx, ty):
                    return True
        return False

    def move(self, dx, dy, dmap):
        """先移動 x 再移動 y；撞牆時一點一點逼近，所以能沿著牆滑動。"""
        for axis, delta in ((0, dx), (1, dy)):
            if delta == 0:
                continue
            step = 1.0 if delta > 0 else -1.0
            remaining = delta
            while remaining != 0:
                part = step if abs(remaining) > 1 else remaining
                nx = self.x + (part if axis == 0 else 0)
                ny = self.y + (part if axis == 1 else 0)
                if self.collides_at(nx, ny, dmap):
                    break
                self.x, self.y = nx, ny
                remaining -= part

    def update_physics(self, dt, game):
        self.flash = max(0.0, self.flash - dt)
        self.anim += dt
        if abs(self.kvx) + abs(self.kvy) > 1:
            self.move(self.kvx * dt, self.kvy * dt, game.dmap)
            decay = max(0.0, 1 - 10 * dt)
            self.kvx *= decay
            self.kvy *= decay
        else:
            self.kvx = self.kvy = 0.0

    # ---- 繪製 ----
    anim_name = None     # 素材包中的動畫名稱前綴，例如 "knight_m"
    sprite_scale = 1
    draw_h = 16          # 最近一次畫出的高度（血條位置用）

    def body_offset(self):
        return 0

    def current_image(self):
        """依動作（idle / run）與時間挑選動畫影格。"""
        name = sprites.frame(self.anim_name, "run" if self.moving else "idle", self.anim_time())
        return sprites.get(name, flip=self.facing < 0, white=self.flash > 0,
                           scale=self.sprite_scale, mult=self.tint())

    def anim_time(self):
        return self.anim

    def tint(self):
        return None

    def draw(self, surf, cam):
        img = self.current_image()
        self.draw_h = img.get_height()
        sh = sprites.shadow(max(8, img.get_width() - 4))
        surf.blit(sh, (round(self.x - cam[0] - sh.get_width() / 2), round(self.y - cam[1] + 1)))
        surf.blit(img, (round(self.x - cam[0] - img.get_width() / 2),
                        round(self.y - cam[1] - img.get_height() + 4 + self.body_offset())))

    def to_dict(self):
        d = super().to_dict()
        d.update(hp=self.hp, max_hp=self.max_hp)
        return d

    def load_state(self, d):
        super().load_state(d)
        self.hp, self.max_hp = d["hp"], d["max_hp"]


def draw_held(surf, cam, owner, img, angle, recoil=0.0):
    """把手上的武器畫成朝 angle 方向。"""
    rot = sprites.rotated(img, angle)
    reach = img.get_width() / 2 - 2 - recoil
    cx = owner.x + owner.facing * 2 + math.cos(angle) * reach
    cy = owner.y - 6 + math.sin(angle) * reach + owner.body_offset()
    surf.blit(rot, (round(cx - cam[0] - rot.get_width() / 2), round(cy - cam[1] - rot.get_height() / 2)))
