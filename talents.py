"""天賦（Roguelike 的 build 系統）：每通過一層，從隨機 3 個天賦中選 1 個，效果永久疊加到這一局結束。

每個天賦是一個 Talent 子類別，覆寫 apply() 修改玩家數值。
max_stacks 限制同一天賦最多能拿幾次；useful() 判斷對目前的武器有沒有用（例如拿劍時不會抽到「穿透」）。
roll_choices() 產生選擇畫面的選項：一般是「1 個遺物 + 其餘數值天賦」，惡魔契約則是全部遺物。
"""
import random

from config import RED, ORANGE, YELLOW, GREEN, CYAN, BLUE, PURPLE, WHITE
from relics import roll_relics


class Talent:
    is_relic = False
    name = "天賦"
    desc = ""
    color = WHITE
    max_stacks = 99

    @classmethod
    def available(cls, player):
        return player.talents.count(cls.__name__) < cls.max_stacks

    @classmethod
    def useful(cls, player):
        return True

    @classmethod
    def apply(cls, player):
        raise NotImplementedError


class Fury(Talent):
    name, desc, color = "狂暴", "所有傷害 +20%", RED

    @classmethod
    def apply(cls, p):
        p.damage_mult += 0.2


class Swift(Talent):
    name, desc, color, max_stacks = "疾風", "移動速度 +15%", CYAN, 3

    @classmethod
    def apply(cls, p):
        p.speed_mult += 0.15


class Vitality(Talent):
    name, desc, color = "強壯", "最大 HP +8，並回復 8 HP", GREEN

    @classmethod
    def apply(cls, p):
        p.max_hp += 8
        p.heal(8)


class Toughness(Talent):
    name, desc, color, max_stacks = "堅韌", "受到的傷害 -1", (170, 175, 190), 2

    @classmethod
    def apply(cls, p):
        p.defense += 1


class QuickHands(Talent):
    name, desc, color, max_stacks = "迅捷", "攻擊速度 +20%", YELLOW, 3

    @classmethod
    def apply(cls, p):
        p.cooldown_mult *= 0.83


class MultiShot(Talent):
    name, desc, color, max_stacks = "多重射擊", "遠程武器每次多發射 1 發", ORANGE, 2

    @classmethod
    def useful(cls, player):
        return any(hasattr(w, "projectile_cls") for w in player.weapons)

    @classmethod
    def apply(cls, p):
        p.extra_shots += 1


class Piercing(Talent):
    name, desc, color, max_stacks = "穿透", "子彈可以多穿過 1 個敵人", (200, 200, 255), 2

    @classmethod
    def useful(cls, player):  # 火球一碰到就爆炸，穿透對它沒用
        return any(hasattr(w, "projectile_cls") and not hasattr(w.projectile_cls, "blast")
                   for w in player.weapons)

    @classmethod
    def apply(cls, p):
        p.pierce += 1


class Vampire(Talent):
    name, desc, color, max_stacks = "吸血", "每擊殺一個敵人回復 1 HP", (200, 40, 80), 3

    @classmethod
    def apply(cls, p):
        p.lifesteal += 1


class Sharpshooter(Talent):
    name, desc, color, max_stacks = "鷹眼", "暴擊率 +10%（暴擊造成 2 倍傷害）", YELLOW, 3

    @classmethod
    def apply(cls, p):
        p.crit_chance += 0.10


class Meditation(Talent):
    name, desc, color, max_stacks = "冥想", "最大 MP +30，MP 回復 +3/秒", BLUE, 3

    @classmethod
    def apply(cls, p):
        p.max_mp += 30
        p.mp_regen += 3


class SkillMaster(Talent):
    name, desc, color, max_stacks = "技能大師", "職業技能冷卻 -25%", PURPLE, 2

    @classmethod
    def apply(cls, p):
        p.skill_cd_mult *= 0.75


class Greed(Talent):
    name, desc, color, max_stacks = "貪婪", "撿到的金幣 +50%", (250, 200, 60), 2

    @classmethod
    def apply(cls, p):
        p.gold_mult += 0.5


class Phoenix(Talent):
    name, desc, color, max_stacks = "不死鳥", "死亡時以一半 HP 復活一次", (255, 120, 40), 1

    @classmethod
    def apply(cls, p):
        p.revives += 1


ALL_TALENTS = [Fury, Swift, Vitality, Toughness, QuickHands, MultiShot, Piercing, Vampire,
               Sharpshooter, Meditation, SkillMaster, Greed, Phoenix]
TALENTS_BY_NAME = {t.__name__: t for t in ALL_TALENTS}


def roll_talents(player, count, rng=random):
    pool = [t for t in ALL_TALENTS if t.available(player) and t.useful(player)]
    return rng.sample(pool, min(count, len(pool)))


def roll_choices(player, count, mode="mixed", rng=random):
    """mode = "mixed"：1 個遺物 + (count-1) 個數值天賦，順序打亂；"relic"：count 個遺物。"""
    if mode == "relic":
        return roll_relics(player, count, rng)
    relics = roll_relics(player, 1, rng)
    choices = roll_talents(player, count - len(relics), rng) + relics
    rng.shuffle(choices)
    return choices


def grant(player, talent, game):
    talent.apply(player)
    player.talents.append(talent.__name__)
    game.log(f"獲得天賦【{talent.name}】：{talent.desc}", talent.color)
