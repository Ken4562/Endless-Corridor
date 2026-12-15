"""武器（也是 Item，所以能掉在地上、存檔）：

    Weapon                  冷卻、MP 消耗、稀有度；子類別實作 fire()
    ├── MeleeWeapon         扇形範圍揮砍，還能打掉敵人的子彈
    │   └── Sword
    └── RangedWeapon        發射 projectile_cls，可設定一次幾發、散射角度
        ├── Bow
        │   └── TripleBow   一次三發
        ├── Daggers         射速快
        └── Staff           消耗 MP，發射會爆炸的火球

稀有度：普通 / 精良 / 稀有 / 傳說，傷害倍率 ×1.0 / ×1.5 / ×2.2 / ×3.2（TIER_POWER）。
掉落時用 roll_tier() 依樓層深度抽稀有度，傳說最多只有 10% 機率。

升星：撿到和手上「同種類、同稀有度」的武器時，不會交換，而是當作素材併入手上那把。
累積 STAR_COPIES[目前星數] 把就升一星，每星傷害 +25%，最多 MAX_STARS 星；滿星後重複的武器換成金幣。

詛咒武器（惡魔契約）：任何武器都可以帶一個 curse，傷害 ×1.6，但帶在身上時有副作用，而且丟不掉
（撿新武器時不能拿它交換，只能換掉另一格）。副作用在 Player 裡依 curses() 判斷。
"""
import math
import random

import sfx
import sprites
from effects import Slash
from entity import draw_held
from items import Item
from projectiles import HAND, Arrow, Knife, Fireball

TIER_NAMES = ["", "精良", "稀有", "傳說"]
TIER_COLORS = [(225, 225, 225), (120, 225, 130), (100, 165, 255), (255, 170, 60)]
CURSE_COLOR = (215, 70, 140)

# 詛咒代號: (名稱, 說明)
CURSES = {
    "bleed": ("流血", "每 5 秒失去 1 HP（不會因此死亡）"),
    "fragile": ("脆弱", "受到的傷害 +1"),
    "poor": ("窮困", "獲得的金幣 -50%"),
}
CURSE_POWER = 1.6

TIER_POWER = [1.0, 1.5, 2.2, 3.2]   # 各稀有度的傷害倍率
MAX_STARS = 3
STAR_COPIES = [1, 2, 3]             # 從 n 星升到 n+1 星需要的重複武器數
STAR_POWER = 0.25                   # 每顆星的傷害加成


def tier_weights(depth):
    """第 depth 層掉落武器時，普通 / 精良 / 稀有 / 傳說 的權重（合計 100）。"""
    legend = min(10, max(0, depth - 2))
    rare = min(50, 5 + 4 * (depth - 1))
    common = max(5, 70 - 7 * (depth - 1))
    return [common, 100 - common - rare - legend, rare, legend]


def roll_tier(depth, rng=None, min_tier=0):
    """依樓層抽稀有度；低於 min_tier 的機率併入 min_tier。只消耗一次亂數。"""
    weights = tier_weights(depth)
    weights = [0] * min_tier + [sum(weights[:min_tier + 1])] + weights[min_tier + 1:]
    r = (rng or random).random() * sum(weights)
    for tier, w in enumerate(weights):
        r -= w
        if r < 0:
            return tier
    return 3


class Weapon(Item):
    auto_pickup = False
    base_name = "武器"
    tier_sprites = []   # 各稀有度使用的素材圖（素材包中的 weapon_*）
    damage = 1
    cooldown = 0.5
    mp_cost = 0
    sound = None        # 攻擊音效（sfx.py 的名稱）

    def __init__(self, x=0, y=0, depth=1, rng=None, tier=None, curse=None):
        super().__init__(x, y, depth, rng)
        if tier is None:
            tier = roll_tier(depth, rng)
        self.tier = max(0, min(3, tier))
        self.curse = curse
        self.stars = 0      # 升星數
        self.copies = 0     # 往下一星累積的重複武器數
        self.timer = 0.0

    @property
    def name(self):
        stars = (" " + "★" * self.stars) if self.stars else ""
        return ("詛咒" if self.curse else "") + TIER_NAMES[self.tier] + self.base_name + stars

    @property
    def power(self):
        return (self.damage * TIER_POWER[self.tier] * (1 + STAR_POWER * self.stars)
                * (CURSE_POWER if self.curse else 1))

    @property
    def max_starred(self):
        return self.stars >= MAX_STARS

    @property
    def copies_needed(self):
        return 0 if self.max_starred else STAR_COPIES[self.stars]

    def can_absorb(self, other):
        """other 能不能當作升星素材併進這把：同種類、同稀有度、沒詛咒、本身沒升過星。"""
        return (type(other) is type(self) and other.tier == self.tier
                and not other.curse and other.stars == 0 and other.copies == 0)

    def absorb(self):
        """吃掉一把重複武器。回傳 True 表示升星了。"""
        self.copies += 1
        if self.copies >= self.copies_needed:
            self.stars += 1
            self.copies = 0
            return True
        return False

    def star_text(self):
        """升星進度，例如「★1 (1/2)」。"""
        if self.max_starred:
            return f"★{self.stars} 滿星"
        return f"★{self.stars} ({self.copies}/{self.copies_needed})"

    @property
    def color(self):
        return CURSE_COLOR if self.curse else TIER_COLORS[self.tier]

    @property
    def curse_text(self):
        return "【{}】{}".format(*CURSES[self.curse]) if self.curse else ""

    def image(self):
        name = self.tier_sprites[min(self.tier, len(self.tier_sprites) - 1)]
        return sprites.get("rot:" + name)

    def describe(self):
        s = f"{self.name}  傷害 {self.power:.0f}"
        s += f"  {self.star_text()}" if self.stars or self.copies else ""
        s += f"  MP {self.mp_cost}" if self.mp_cost else ""
        return s + (f"  {self.curse_text}" if self.curse else "")

    def tick(self, dt):
        self.timer = max(0.0, self.timer - dt)

    def try_fire(self, owner, game):
        if self.timer > 0:
            return False
        if owner.mp < self.mp_cost:
            game.hint("MP 不足！")
            return False
        owner.mp -= self.mp_cost
        self.timer = self.cooldown * owner.attack_cd_mult()
        owner.attack_anim = 0.12
        self.fire(owner, game, owner.aim)
        if self.sound:
            sfx.play(self.sound)
        return True

    def fire(self, owner, game, angle):
        raise NotImplementedError

    def muzzle(self, owner, angle, dist=12):
        return owner.x + math.cos(angle) * dist, owner.y - HAND + math.sin(angle) * dist

    def draw_held(self, surf, cam, owner):
        draw_held(surf, cam, owner, self.image(), owner.aim, recoil=owner.attack_anim * 20)

    def to_dict(self):
        d = super().to_dict()
        d["tier"] = self.tier
        d["curse"] = self.curse
        d["stars"] = self.stars
        d["copies"] = self.copies
        return d

    def load_state(self, d):
        super().load_state(d)
        self.tier = d["tier"]
        self.curse = d.get("curse")
        self.stars = d.get("stars", 0)
        self.copies = d.get("copies", 0)


def angle_diff(a, b):
    return abs((a - b + math.pi) % math.tau - math.pi)


class MeleeWeapon(Weapon):
    reach = 24
    arc = 130

    def fire(self, owner, game, angle):
        game.effects.append(Slash(owner, angle, self.reach, self.color, self.arc))
        half = math.radians(self.arc / 2)
        for m in list(game.monsters):
            if not m.active:
                continue
            d = math.hypot(m.x - owner.x, m.y - owner.y)
            to_m = math.atan2(m.y - owner.y, m.x - owner.x)
            if d <= self.reach + m.radius and (angle_diff(to_m, angle) <= half or d < 10):
                owner.deal_damage(m, self.power * owner.damage_mult, game)
                m.knockback(to_m, 160)
        for p in game.projectiles:  # 揮砍可以打掉敵人的子彈
            if p.team == "player" or not p.destructible:
                continue
            d = math.hypot(p.x - owner.x, p.y - (owner.y - HAND))
            if d <= self.reach + 4 and angle_diff(math.atan2(p.y - owner.y + HAND, p.x - owner.x), angle) <= half:
                p.dead = True
                game.burst(p.x, p.y, (255, 255, 255), 4)

    def draw_held(self, surf, cam, owner):
        swing = 0.0
        if owner.attack_anim > 0:  # 揮砍時武器從一側掃到另一側
            swing = math.radians(self.arc) * (0.5 - owner.attack_anim / 0.12)
        draw_held(surf, cam, owner, self.image(), owner.aim + swing)


class Sword(MeleeWeapon):
    base_name = "長劍"
    tier_sprites = ["weapon_rusty_sword", "weapon_regular_sword", "weapon_red_gem_sword",
                    "weapon_golden_sword"]
    damage = 7
    cooldown = 0.35
    sound = "swing"


class RangedWeapon(Weapon):
    projectile_cls = Arrow
    shots = 1
    fan = 0         # 多發時的角度間隔（度）
    spread = 3      # 隨機誤差（度）

    def fire(self, owner, game, angle):
        mx, my = self.muzzle(owner, angle)
        shots = self.shots + owner.extra_shots       # 天賦「多重射擊」
        fan = self.fan or 10
        for i in range(shots):
            offset = (i - (shots - 1) / 2) * fan + random.uniform(-self.spread, self.spread)
            game.projectiles.append(self.projectile_cls(
                mx, my, angle + math.radians(offset), self.power * owner.damage_mult,
                team="player", owner=owner, pierce=owner.pierce))


class Bow(RangedWeapon):
    base_name = "短弓"
    tier_sprites = ["weapon_bow"]
    damage = 6
    cooldown = 0.4
    sound = "bow"


class TripleBow(Bow):
    base_name = "三連弓"
    tier_sprites = ["weapon_bow_2"]
    damage = 4
    cooldown = 0.6
    shots = 3
    fan = 12


class Daggers(RangedWeapon):
    base_name = "飛刀"
    tier_sprites = ["weapon_knife"]
    projectile_cls = Knife
    damage = 3
    cooldown = 0.15
    spread = 5
    sound = "dagger"


class Staff(RangedWeapon):
    base_name = "法杖"
    tier_sprites = ["weapon_green_magic_staff", "weapon_green_magic_staff",
                    "weapon_red_magic_staff"]
    projectile_cls = Fireball
    damage = 7
    cooldown = 0.45
    mp_cost = 4
    sound = "cast"


WEAPON_TYPES = [Sword, Bow, TripleBow, Daggers, Staff]
