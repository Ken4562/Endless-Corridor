"""事件房：取代部分商店（第 4、9、14… 層），二選一出現：

惡魔祭壇（DemonDeal）：用「最大 HP」當貨幣，換強力的東西。每份契約只能簽一次。
    血之契約  最大 HP -6 → 從 3 個遺物中選 1 個
    力量契約  最大 HP -5 → 所有傷害 +30%
    詛咒契約  最大 HP -4 → 一把詛咒的傳說武器（傷害 ×1.6，但有副作用、丟不掉）

賭博商人（GambleBox）：花金幣開神秘箱，可能賺也可能虧。每個箱子可以開 3 次，每開一次漲價 50%。
    箱子越貴，大獎越好，但開出擬態怪的機率也越高（見 GAMBLE_TABLE）。

兩者都是 ShopItem 的子類別，覆寫 buy() / price_label() / action_text()，Game 不需要知道差別（多型）。
"""
import math
import random

import sfx
import sprites
from config import RED, GREY, YELLOW, GREEN, GOLD, PURPLE, TILE, CURSE
from effects import Ring
from items import ShopItem, Merchant, HealthPotion, ManaPotion
from monsters import Mimic
from weapons import WEAPON_TYPES, CURSES, roll_tier

MIN_MAX_HP = 10   # 簽完契約後最大 HP 至少要剩這麼多


class DemonNPC(Merchant):
    name = "惡魔"
    anim = "chort"


class Gambler(Merchant):
    name = "賭博商人"
    anim = "doc"


# 契約代號: (名稱, 說明, 最大 HP 代價)
DEALS = {
    "relic": ("血之契約", "從 3 個遺物中選 1 個", 6),
    "power": ("力量契約", "所有傷害 +30%", 5),
    "curse": ("詛咒契約", "獲得一把詛咒的傳說武器", 4),
}


class DemonDeal(ShopItem):
    def __init__(self, x, y, depth=1, rng=None, kind="relic", price=0, product=None):
        super().__init__(x, y, depth, rng, kind, price or DEALS[kind][2], product)

    @property
    def name(self):
        return DEALS[self.kind][0]

    def describe(self):
        extra = f"（{self.product.curse_text}）" if self.kind == "curse" else ""
        return f"{self.name}：{DEALS[self.kind][1]}{extra}"

    def action_text(self):
        return f"E 簽訂 {self.describe()}  代價：最大 HP -{self.price}"

    def price_label(self, player):
        ok = player.max_hp - self.price >= MIN_MAX_HP
        return f"-{self.price} HP上限", RED if ok else GREY

    def image(self):
        if self.kind == "curse":
            return self.product.image()
        if self.kind == "relic":
            return sprites.get("talent", tint=(220, 40, 70))
        return sprites.get("skull")

    def buy(self, player, game):
        if player.max_hp - self.price < MIN_MAX_HP:
            game.hint("生命上限不夠，惡魔不屑一顧")
            return False
        if self.kind == "curse" and player.swap_slot() is None:
            game.hint("詛咒武器丟不掉！")
            return False
        player.max_hp -= self.price
        player.hp = min(player.hp, player.max_hp)
        game.add_text(player.x, player.y - 24, f"最大 HP -{self.price}", RED)
        game.effects.append(Ring(player.x, player.y - 6, 24, (200, 30, 60)))
        game.log(f"與惡魔簽訂了【{self.name}】", (220, 60, 80))
        sfx.play("deal")
        if self.kind == "relic":
            game.offer_talents(after="resume", mode="relic")
        elif self.kind == "power":
            player.damage_mult += 0.3
            game.log("力量湧現：所有傷害 +30%", RED)
        else:
            player.pick_weapon(self.product, game)
        return True

    def draw(self, surf, cam):
        x, y = round(self.x - cam[0]), round(self.y - cam[1])
        surf.fill((45, 12, 20), (x - 9, y - 4, 18, 8))        # 血色祭壇
        surf.fill((150, 30, 50), (x - 9, y - 4, 18, 1))
        glow = int(2 + math.sin(self.t * 4) * 1.5)
        surf.fill((200, 40, 60), (x - 1, y - 4 - glow, 2, 1))
        img = self.image()
        bob = math.sin(self.t * 3) * 1.5
        surf.blit(img, (x - img.get_width() // 2, round(y - 7 - img.get_height() + bob)))


# 箱子大小: (名稱, 價格函式, 大獎倍率, 抽獎表 [(結果, 權重)])
GAMBLE_TABLE = [
    ("小神秘箱", lambda d: 15 + 5 * d, 1.6,
     [("nothing", 30), ("gold", 25), ("potion", 25), ("talent", 10), ("mimic", 10)]),
    ("中神秘箱", lambda d: 35 + 10 * d, 2.0,
     [("nothing", 20), ("gold", 20), ("weapon", 25), ("talent", 20), ("mimic", 15)]),
    ("大神秘箱", lambda d: 70 + 15 * d, 2.5,
     [("nothing", 20), ("gold", 20), ("relic", 25), ("legend", 15), ("mimic", 20)]),
]


class GambleBox(ShopItem):
    max_uses = 3

    def __init__(self, x, y, depth=1, rng=None, kind=0, price=0, product=None):
        super().__init__(x, y, depth, rng, kind, price or GAMBLE_TABLE[kind][1](depth), product)
        self.depth = depth
        self.uses = self.max_uses
        self.open_t = 0.0     # 開箱動畫（不存檔）

    @property
    def name(self):
        return GAMBLE_TABLE[self.kind][0]

    @property
    def sold_out(self):
        return self.uses <= 0

    def describe(self):
        return f"{self.name}（{self.price} 金幣，剩 {self.uses} 次）"

    def action_text(self):
        return f"E 開啟 {self.describe()}"

    def image(self):
        f = 2 if self.open_t > 0.2 else 1 if self.open_t > 0 else 0
        return sprites.get(f"chest_full_open_anim_f{f}", scale=1 + (self.kind == 2))

    def update(self, dt, game):
        super().update(dt, game)
        self.open_t = max(0.0, self.open_t - dt)

    def buy(self, player, game, rng=random):
        if player.gold < self.price:
            game.hint("金幣不夠！")
            return False
        paid = self.price
        player.gold -= paid
        self.uses -= 1
        self.price = round(self.price * 1.5)
        self.open_t = 0.4
        sfx.play("open_box")
        _, _, mult, table = GAMBLE_TABLE[self.kind]
        outcome = weighted(rng, table)
        getattr(self, f"win_{outcome}")(player, game, paid, mult)
        return True

    # ---- 開箱結果：一個結果一個方法 ----
    def drop_pos(self):
        return self.x + random.uniform(-8, 8), self.y + TILE * 1.5

    def win_nothing(self, player, game, paid, mult):
        game.add_text(self.x, self.y - 20, "空的……", GREY)
        sfx.play("dud")
        game.log(f"{self.name}裡什麼都沒有……", GREY)

    def win_gold(self, player, game, paid, mult):
        amount = round(paid * mult)
        player.gold += amount
        game.add_text(self.x, self.y - 20, f"+{amount}", YELLOW)
        game.burst(self.x, self.y - 8, GOLD, 16)
        sfx.play("jackpot")
        game.log(f"大賺一筆！拿回 {amount} 金幣", YELLOW)

    def win_potion(self, player, game, paid, mult):
        x, y = self.drop_pos()
        game.items += [HealthPotion(x - 6, y, self.depth), ManaPotion(x + 6, y, self.depth)]
        game.log("開出了兩瓶藥水", GREEN)

    def _weapon(self, game, tier):
        x, y = self.drop_pos()
        w = random.choice(WEAPON_TYPES)(x, y, self.depth, tier=tier)
        game.items.append(w)
        game.log(f"開出了 {w.name}！", w.color)

    def win_weapon(self, player, game, paid, mult):
        self._weapon(game, roll_tier(self.depth, min_tier=1))

    def win_legend(self, player, game, paid, mult):
        self._weapon(game, 3)

    def win_talent(self, player, game, paid, mult):
        game.log("開出了一個天賦！", PURPLE)
        game.offer_talents(after="resume")

    def win_relic(self, player, game, paid, mult):
        game.log("開出了遺物！", PURPLE)
        game.offer_talents(after="resume", mode="relic")

    def win_mimic(self, player, game, paid, mult):
        m = Mimic(self.x, self.y + TILE, self.depth, room_id=game.event_room)
        if m.collides_at(m.x, m.y, game.dmap):
            m.x, m.y = self.x, self.y + 4
        m.active = True
        game.monsters.append(m)
        game.shake(4)
        sfx.play("mimic")
        game.add_text(self.x, self.y - 20, "是擬態怪！", RED)
        game.log("箱子張開了嘴……是擬態怪！", RED)

    def to_dict(self):
        d = super().to_dict()
        d.update(uses=self.uses, depth=self.depth)
        return d

    def load_state(self, d):
        super().load_state(d)
        self.uses, self.depth = d["uses"], d["depth"]


def weighted(rng, table):
    roll = rng.uniform(0, sum(w for _, w in table))
    for key, w in table:
        roll -= w
        if roll <= 0:
            return key
    return table[-1][0]


def demon_items(cx, cy, depth, rng):
    weapon = rng.choice(WEAPON_TYPES)(0, 0, depth, rng, tier=3, curse=rng.choice(list(CURSES)))
    deals = [("relic", None), ("power", None), ("curse", weapon)]
    items = [DemonNPC(cx, cy - TILE * 2)]
    for i, (kind, product) in enumerate(deals):
        items.append(DemonDeal(cx + (i - 1) * 40, cy + TILE, depth, rng, kind, product=product))
    return items


def gamble_items(cx, cy, depth, rng):
    items = [Gambler(cx, cy - TILE * 2)]
    for i in range(3):
        items.append(GambleBox(cx + (i - 1) * 40, cy + TILE, depth, rng, kind=i))
    return items


EVENT_KINDS = {
    "demon": ("惡魔祭壇", CURSE, demon_items, "這層有惡魔祭壇……用生命換取力量（小地圖紅框）"),
    "gamble": ("賭博商人", PURPLE, gamble_items, "這層有賭博商人！試試手氣吧（小地圖紫框）"),
}
