"""地上的道具：

    Item
    ├── Consumable          走過去自動使用（有效才會被撿走）→ 子類別實作 apply()
    │   └── HealthPotion
    │       └── ManaPotion  繼承藥水的外觀與存檔欄位，只改效果
    ├── Gold                靠近會被吸過來，撿到加金幣
    ├── Weapon              要按 E 撿起（weapons.py）
    ├── ShopItem            商店商品：按 E 花金幣購買（裡面包著另一個道具或天賦）
    │   ├── DemonDeal       惡魔契約：用最大 HP 換東西（events.py）
    │   └── GambleBox       賭博商人的神秘箱，可以重複開（events.py）
    └── Merchant            商人（裝飾用 NPC）
        ├── DemonNPC        惡魔（events.py）
        └── Gambler         賭博商人（events.py）
"""
import math
import random

import sfx
import sprites
from config import GREEN, BLUE, YELLOW, GREY
from entity import Entity


class Item(Entity):
    auto_pickup = True
    radius = 6

    def __init__(self, x, y, depth=1, rng=None):
        super().__init__(x, y)
        self.t = random.uniform(0, 6)

    def describe(self):
        return self.name

    def image(self):
        return sprites.get(self.sprite)

    def update(self, dt, game):
        self.t += dt

    def on_pickup(self, player, game):
        """回傳 True 表示道具被撿走。"""
        return False

    def draw(self, surf, cam):
        img = self.image()
        bob = math.sin(self.t * 3) * 1.5
        sh = sprites.shadow(max(4, img.get_width() - 2))
        surf.blit(sh, (round(self.x - cam[0] - sh.get_width() / 2), round(self.y - cam[1])))
        surf.blit(img, (round(self.x - cam[0] - img.get_width() / 2),
                        round(self.y - cam[1] - img.get_height() - 1 + bob)))


class Consumable(Item):
    def on_pickup(self, player, game):
        return self.apply(player, game)

    def apply(self, player, game):
        raise NotImplementedError


class HealthPotion(Consumable):
    name = "治療藥水"
    sprite = "flask_big_red"

    def __init__(self, x, y, depth=1, rng=None):
        super().__init__(x, y, depth, rng)
        self.amount = 4 + depth          # 回復量（原本 6 + depth*2，調低）

    def apply(self, player, game):
        if player.hp >= player.max_hp:
            return False
        healed = player.heal(self.amount)
        game.add_text(player.x, player.y - 20, f"+{healed}", GREEN)
        sfx.play("potion")
        return True

    def to_dict(self):
        d = super().to_dict()
        d["amount"] = self.amount
        return d

    def load_state(self, d):
        super().load_state(d)
        self.amount = d["amount"]


class ManaPotion(HealthPotion):
    name = "魔力藥水"
    sprite = "flask_big_blue"

    def __init__(self, x, y, depth=1, rng=None):
        super().__init__(x, y, depth, rng)
        self.amount = 40

    def apply(self, player, game):
        if player.mp >= player.max_mp:
            return False
        player.mp = min(player.max_mp, player.mp + self.amount)
        game.add_text(player.x, player.y - 20, f"+{self.amount} MP", BLUE)
        sfx.play("potion")
        return True


class ShopItem(Item):
    """商店商品。kind：weapon / potion_hp / potion_mp / talent。"""
    auto_pickup = False

    def __init__(self, x, y, depth=1, rng=None, kind="potion_hp", price=0, product=None):
        super().__init__(x, y, depth, rng)
        self.kind, self.price, self.product = kind, price, product

    @property
    def name(self):
        return "神秘天賦" if self.kind == "talent" else self.product.name

    sold_out = True      # 買了之後從架上移除（神秘箱可以重複買，會覆寫成 False）

    def describe(self):
        return f"{self.name}（{self.price} 金幣）"

    def action_text(self):
        return f"E 購買 {self.describe()}"

    def price_label(self, player):
        """商品下方的價格文字與顏色。"""
        return str(self.price), YELLOW if player.gold >= self.price else GREY

    def image(self):
        return sprites.get("talent") if self.kind == "talent" else self.product.image()

    def buy(self, player, game):
        """回傳 True 表示購買成功（sold_out 的商品會從架上移除）。"""
        if player.gold < self.price:
            game.hint("金幣不夠！")
            return False
        if self.kind == "weapon":
            target = player.merge_target(self.product)
            if target is not None and target.max_starred:
                game.hint("同種類的武器已經滿星了")
                return False
            if target is None and player.swap_slot() is None:
                game.hint("詛咒武器丟不掉！")
                return False
        if self.kind == "potion_hp" and player.hp >= player.max_hp:
            game.hint("HP 已經是滿的")
            return False
        if self.kind == "potion_mp" and player.mp >= player.max_mp:
            game.hint("MP 已經是滿的")
            return False
        player.gold -= self.price
        if self.kind == "weapon":
            player.pick_weapon(self.product, game)
        elif self.kind == "talent":
            game.offer_talents(after="resume")
        else:
            self.product.apply(player, game)
        game.log(f"購買了 {self.name}", YELLOW)
        sfx.play("buy")
        return True

    def draw(self, surf, cam):
        x, y = round(self.x - cam[0]), round(self.y - cam[1])
        surf.fill((30, 26, 40), (x - 8, y - 4, 16, 7))       # 展示台
        surf.fill((120, 105, 150), (x - 8, y - 4, 16, 1))
        img = self.image()
        bob = math.sin(self.t * 3) * 1.5
        surf.blit(img, (x - img.get_width() // 2, round(y - 6 - img.get_height() + bob)))

    def to_dict(self):
        d = super().to_dict()
        d.update(kind=self.kind, price=self.price,
                 product=self.product.to_dict() if self.product else None)
        return d

    def load_state(self, d):
        super().load_state(d)
        self.kind, self.price = d["kind"], d["price"]
        self.product = Entity.from_dict(d["product"]) if d["product"] else None


class Merchant(Item):
    name = "商人"
    anim = "dwarf_m"
    auto_pickup = False

    def draw(self, surf, cam):
        img = sprites.get(sprites.frame(self.anim, "idle", self.t), flip=math.sin(self.t * 0.7) < 0)
        surf.blit(sprites.shadow(12), (round(self.x - cam[0] - 6), round(self.y - cam[1] + 1)))
        surf.blit(img, (round(self.x - cam[0] - img.get_width() / 2),
                        round(self.y - cam[1] - img.get_height() + 3)))


class Gold(Item):
    name = "金幣"

    def __init__(self, x, y, depth=1, rng=None):
        super().__init__(x, y, depth, rng)
        self.amount = (rng or random).randint(2, 5) * depth

    def image(self):
        return sprites.get(sprites.frame("coin", "spin", self.t))  # 旋轉動畫

    def update(self, dt, game):
        super().update(dt, game)
        p = game.player
        d = self.distance_to(p)
        if 0 < d < 40:  # 磁吸
            a = self.angle_to(p)
            self.x += math.cos(a) * 140 * dt
            self.y += math.sin(a) * 140 * dt

    def on_pickup(self, player, game):
        amount = round(self.amount * player.gold_gain_mult())
        player.gold += amount
        game.add_text(player.x, player.y - 20, f"+{amount}", YELLOW)
        sfx.play("coin")
        return True

    def to_dict(self):
        d = super().to_dict()
        d["amount"] = self.amount
        return d

    def load_state(self, d):
        super().load_state(d)
        self.amount = d["amount"]
