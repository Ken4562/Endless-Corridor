"""遺物（觸發型天賦）：和數值天賦分開，最多帶 MAX_RELICS 個，滿了要拿新的就得丟掉一個。

觸發系統：Player.trigger(勾點, game, ...) 依序呼叫每個遺物同名的方法（多型）。5 個勾點：
    on_kill(p, game, monster)              擊殺敵人時
    on_hit(p, game, target, dmg, crit)     玩家的攻擊命中時
    on_crit(p, game, target, dmg)          暴擊時
    on_skill(p, game)                      使用職業技能時
    on_room_clear(p, game, room_index)     清空房間時
遺物自己造成的傷害呼叫 deal_damage(..., proc=False)，不會再觸發 on_hit / on_crit，避免無限連鎖。
（擊殺例外：屍爆炸死的敵人一樣算擊殺，所以可以連環引爆，這是刻意的。）

流派：每個遺物屬於一個流派（tag）；同流派持有 RESONANCE 個就「共鳴」，得到額外效果（見 TAGS），
效果在 Player 裡用 has_resonance() 即時判斷，不需要另外存檔。

遺物類別本身沒有狀態；需要記住的東西（計數器、內部冷卻）存在 player.relic_state，可以直接存檔。
"""
import math
import random

import sfx
from config import RED, YELLOW, PURPLE, GOLD
from effects import Ring, Lightning
from items import Gold
from projectiles import HAND, Knife, Bomb

# 流派代號: (名稱, 顏色, 共鳴效果)
TAGS = {
    "kill": ("擊殺流", RED, "擊殺時回復 1 HP"),
    "crit": ("暴擊流", YELLOW, "暴擊傷害 2 倍 → 2.5 倍"),
    "skill": ("技能流", PURPLE, "職業技能冷卻 -20%"),
    "gold": ("金幣流", GOLD, "獲得的金幣 +30%"),
}
RESONANCE = 2          # 同流派幾個遺物觸發共鳴
HOOKS = ("on_kill", "on_hit", "on_crit", "on_skill", "on_room_clear")


class Relic:
    is_relic = True
    name = "遺物"
    tag = "kill"
    trigger = "擊殺時"     # 顯示在卡片上的觸發條件
    desc = ""
    short = "!"            # 觸發時飄出的文字
    sound = "proc"         # 觸發時的音效
    color = RED

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        cls.color = TAGS[cls.tag][1]

    @classmethod
    def tag_name(cls):
        return TAGS[cls.tag][0]

    # ---- 共用工具 ----
    @classmethod
    def state(cls, p):
        return p.relic_state.setdefault(cls.__name__, {})

    @classmethod
    def ready(cls, p, game, cooldown, key="t"):
        """內部冷卻：距離上次觸發不到 cooldown 秒就回傳 False。"""
        st = cls.state(p)
        if game.play_time - st.get(key, -99.0) < cooldown:
            return False
        st[key] = round(game.play_time, 2)
        return True

    @classmethod
    def pop(cls, p, game, x, y, text=None):
        """觸發時在畫面上飄字（同一個遺物 0.3 秒內只飄一次，免得洗版）。"""
        if cls.ready(p, game, 0.3, key="text"):
            game.add_text(x, y - 22, text or cls.short, cls.color)
            sfx.play(cls.sound)

    # ---- 5 個勾點：預設什麼都不做，子類別覆寫需要的 ----
    @classmethod
    def on_kill(cls, p, game, monster):
        pass

    @classmethod
    def on_hit(cls, p, game, target, dmg, crit):
        pass

    @classmethod
    def on_crit(cls, p, game, target, dmg):
        pass

    @classmethod
    def on_skill(cls, p, game):
        pass

    @classmethod
    def on_room_clear(cls, p, game, room_index):
        pass


def _active_near(game, x, y, radius, exclude=()):
    return [m for m in game.monsters
            if m.active and m.is_alive and m not in exclude and math.hypot(m.x - x, m.y - y) <= radius + m.radius]


# ================= 擊殺流 =================
class ChainLightning(Relic):
    name, tag, trigger, short = "連鎖閃電", "kill", "擊殺時", "連鎖!"
    sound = "zap"
    desc = "40% 機率放出閃電，在附近敵人之間跳躍最多 3 次"
    chance = 0.4

    @classmethod
    def on_kill(cls, p, game, monster):
        if random.random() >= cls.chance:
            return
        points, hit, src = [(monster.x, monster.y - 6)], [], monster
        for _ in range(3):
            near = _active_near(game, src.x, src.y, 80, exclude=hit)
            if not near:
                break
            t = min(near, key=src.distance_to)
            hit.append(t)
            points.append((t.x, t.y - 6))
            p.deal_damage(t, p.relic_power() * 0.8, game, proc=False)
            src = t
        if hit:
            game.effects.append(Lightning(points))
            cls.pop(p, game, monster.x, monster.y)


class CorpseBlast(Relic):
    name, tag, trigger, short = "屍爆", "kill", "擊殺時", "屍爆!"
    sound = "explode"
    desc = "敵人死亡時爆炸，傷害周圍的敵人（可以連環引爆）"
    radius = 30

    @classmethod
    def on_kill(cls, p, game, monster):
        game.effects.append(Ring(monster.x, monster.y - 4, cls.radius, (255, 120, 60)))
        game.burst(monster.x, monster.y - 4, (255, 120, 60), 8)
        for m in _active_near(game, monster.x, monster.y, cls.radius):
            p.deal_damage(m, p.relic_power() * 0.6, game, proc=False)
        cls.pop(p, game, monster.x, monster.y)


class Bloodlust(Relic):
    name, tag, trigger, short = "嗜血", "kill", "擊殺時", "嗜血!"
    desc = "3 秒內攻擊速度 +15%，最多疊 3 層"

    @classmethod
    def on_kill(cls, p, game, monster):
        stacks = min(3, p.buff_stacks("bloodlust") + 1)
        p.buffs["bloodlust"] = [3.0, stacks]
        cls.pop(p, game, p.x, p.y, f"嗜血×{stacks}")


# ================= 暴擊流 =================
class Ecstasy(Relic):
    name, tag, trigger, short = "狂喜", "crit", "暴擊時", "狂喜!"
    desc = "職業技能的冷卻時間減少 0.4 秒"

    @classmethod
    def on_crit(cls, p, game, target, dmg):
        if p.skill_timer > 0:
            p.skill_timer = max(0.0, p.skill_timer - 0.4)
            cls.pop(p, game, p.x, p.y)


class Rhythm(Relic):
    name, tag, trigger, short = "致命節奏", "crit", "命中時", "節奏!"
    desc = "每命中 6 次，下一次攻擊必定暴擊"
    hits_needed = 6

    @classmethod
    def on_hit(cls, p, game, target, dmg, crit):
        st = cls.state(p)
        st["n"] = st.get("n", 0) + 1
        if st["n"] >= cls.hits_needed:
            st["n"] = 0
            p.guaranteed_crits = 1
            cls.pop(p, game, p.x, p.y)


class Shards(Relic):
    name, tag, trigger, short = "碎星", "crit", "暴擊時", "碎星!"
    sound = "dagger"
    desc = "從目標身上迸出 3 把飛刀，射向四周"

    @classmethod
    def on_crit(cls, p, game, target, dmg):
        if not cls.ready(p, game, 0.2):
            return
        base = random.uniform(0, math.tau)
        for i in range(3):
            k = Knife(target.x, target.y - HAND, base + math.tau * i / 3, p.relic_power() * 0.4,
                      team="player", owner=p, proc=False)
            k.already_hit.add(id(target))
            game.projectiles.append(k)
        cls.pop(p, game, target.x, target.y)


# ================= 技能流 =================
class Afterimage(Relic):
    name, tag, trigger, short = "殘影炸彈", "skill", "使用技能時", "炸彈!"
    desc = "在原地留下一顆炸彈，1 秒後爆炸造成大範圍傷害"

    @classmethod
    def on_skill(cls, p, game):
        game.projectiles.append(Bomb(p.x, p.y, 0, p.relic_power() * 1.5, team="player", owner=p, proc=False))
        cls.pop(p, game, p.x, p.y)


class SwordQi(Relic):
    name, tag, trigger, short = "劍氣", "skill", "使用技能時", "劍氣!"
    desc = "之後 4 秒內，每次攻擊都會多射出一道穿透所有敵人的劍氣"

    @classmethod
    def on_skill(cls, p, game):
        p.buffs["sword_qi"] = [4.0, 1]
        cls.pop(p, game, p.x, p.y)


# ================= 金幣流 =================
class Loot(Relic):
    name, tag, trigger, short = "戰利品", "gold", "清空房間時", "戰利品!"
    desc = "多掉一倍金幣，但下一個房間會多出 2 隻怪物"

    @classmethod
    def on_room_clear(cls, p, game, room_index):
        cx, cy = game.room_center(room_index)
        for _ in range(4):
            game.items.append(Gold(cx + random.uniform(-16, 16), cy + random.uniform(-10, 12), game.depth))
        game.pending_spawns += 2
        cls.pop(p, game, p.x, p.y)
        game.log("戰利品：金幣加倍！下一個房間會多 2 隻怪物", cls.color)


class Interest(Relic):
    name, tag, trigger, short = "利息", "gold", "清空房間時", "利息"
    desc = "獲得持有金幣的 10%（最多 30）"

    @classmethod
    def on_room_clear(cls, p, game, room_index):
        amount = min(30, p.gold // 10)
        if amount:
            p.gold += amount
            cls.pop(p, game, p.x, p.y, f"利息 +{amount}")


ALL_RELICS = [ChainLightning, CorpseBlast, Bloodlust, Ecstasy, Rhythm, Shards, Afterimage, SwordQi,
              Loot, Interest]
RELICS_BY_NAME = {r.__name__: r for r in ALL_RELICS}


def roll_relics(player, n, rng=random):
    pool = [r for r in ALL_RELICS if r.__name__ not in player.relics]
    return rng.sample(pool, min(n, len(pool)))
