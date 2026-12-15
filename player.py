"""玩家角色：Player 基底類別 + 三個職業。

每個職業覆寫：基礎數值、初始武器、cast_skill()（多型）。
Player 覆寫 deal_damage() 加入暴擊；盜賊另外覆寫 do_move()（衝刺）。
天賦與局外強化會修改 damage_mult、speed_mult 等數值欄位（見 STAT_FIELDS）。

遺物（relics.py）透過 trigger() 掛在 5 個勾點上：
    deal_damage() → on_hit / on_crit      on_kill() → on_kill
    use_skill()   → on_skill              Game.update_rooms() → on_room_clear
"""
import math
import random

import sfx
from config import YELLOW, ORANGE, PURPLE, MAX_WEAPONS, MAX_RELICS
from effects import Ring, Particle
from entity import Character, Entity
from projectiles import HAND, Fireball, SwordWave
from relics import RELICS_BY_NAME, TAGS, RESONANCE
from weapons import Sword, Staff, Daggers


class Player(Character):
    is_player = True
    class_name = "冒險者"
    description = ""
    anim_name = "knight_m"
    skill_name = "無"
    skill_desc = ""
    skill_cooldown = 3.0
    skill_sound = None
    base_mp = 40
    mp_regen = 1.0          # 每秒回復 MP
    crit_chance = 0.05      # 暴擊率（2 倍傷害）
    speed = 75
    hw, hh = 4, 3
    radius = 6
    damage_color = (255, 90, 90)
    start_weapon = Sword

    def __init__(self, x, y, name="勇者"):
        super().__init__(x, y)
        self.name = name
        self.level = 1
        self.xp = 0
        self.gold = 0
        self.kills = 0
        self.max_mp = self.base_mp
        self.mp = float(self.max_mp)
        self.weapons = [self.start_weapon(tier=0)]
        self.current = 0
        self.skill_timer = 0.0
        self.invuln = 0.0
        # ---- 可被天賦 / 局外強化修改的數值 ----
        self.damage_mult = 1.0
        self.defense = type(self).defense
        self.crit_chance = type(self).crit_chance
        self.mp_regen = type(self).mp_regen
        self.speed_mult = 1.0
        self.cooldown_mult = 1.0     # 武器冷卻倍率（越小攻速越快）
        self.skill_cd_mult = 1.0
        self.extra_shots = 0
        self.pierce = 0
        self.lifesteal = 0
        self.gold_mult = 1.0
        self.revives = 0
        self.guaranteed_crits = 0    # 遺物「致命節奏」：接下來幾次攻擊必定暴擊
        self.talents = []            # 已獲得的天賦（類別名稱）
        self.relics = []             # 已獲得的遺物（類別名稱，最多 MAX_RELICS 個）
        self.relic_state = {}        # 遺物的計數器、內部冷卻
        self.buffs = {}              # 暫時效果：名稱 → [剩餘秒數, 層數]
        self.bleed_timer = 0.0       # 詛咒「流血」的計時
        self.move_dir = (0.0, 0.0)   # 由 Game 依鍵盤設定
        self.aim = 0.0               # 由 Game 依滑鼠設定（弧度）
        self.attack_anim = 0.0

    @property
    def weapon(self):
        return self.weapons[self.current]

    @property
    def xp_to_next(self):
        return 10 + self.level * 8

    def score(self, depth):
        return depth * 100 + self.kills * 10 + self.gold + (self.level - 1) * 50

    # ---- 遺物 / 觸發系統 ----
    def trigger(self, hook, game, *args):
        """呼叫每個遺物的勾點方法（多型：沒有覆寫的遺物什麼都不做）。"""
        for name in list(self.relics):
            getattr(RELICS_BY_NAME[name], hook)(self, game, *args)

    def tag_count(self, tag):
        return sum(1 for r in self.relics if RELICS_BY_NAME[r].tag == tag)

    def has_resonance(self, tag):
        return self.tag_count(tag) >= RESONANCE

    def add_relic(self, relic, game):
        """回傳 False 表示欄位滿了（要先用 remove_relic 丟掉一個）。"""
        if len(self.relics) >= MAX_RELICS:
            return False
        had = self.has_resonance(relic.tag)
        self.relics.append(relic.__name__)
        game.log(f"獲得遺物【{relic.name}】（{relic.tag_name()}）：{relic.trigger}，{relic.desc}", relic.color)
        if not had and self.has_resonance(relic.tag):
            name, color, effect = TAGS[relic.tag]
            game.log(f"{name}共鳴！{effect}", color)
            sfx.play("resonance")
            game.add_text(self.x, self.y - 30, f"{name}共鳴", color)
            game.effects.append(Ring(self.x, self.y - HAND, 30, color))
        return True

    def remove_relic(self, index, game):
        relic = RELICS_BY_NAME[self.relics.pop(index)]
        self.relic_state.pop(relic.__name__, None)
        game.log(f"丟棄了遺物【{relic.name}】", relic.color)

    def relic_power(self):
        """遺物造成傷害的基準：跟著武器與攻擊倍率成長，後期才不會沒用。"""
        return max(6.0, self.weapon.power) * self.damage_mult

    def buff_stacks(self, name):
        b = self.buffs.get(name)
        return b[1] if b else 0

    def attack_cd_mult(self):
        return self.cooldown_mult * (1 - 0.15 * self.buff_stacks("bloodlust"))

    def crit_mult(self):
        return 2.5 if self.has_resonance("crit") else 2.0

    def gold_gain_mult(self):
        m = self.gold_mult * (1.3 if self.has_resonance("gold") else 1)
        return m * (0.5 if "poor" in self.curses() else 1)

    def curses(self):
        return {w.curse for w in self.weapons if w.curse}

    # ---- 每幀更新 ----
    def update(self, dt, game):
        self.update_physics(dt, game)
        self.skill_timer = max(0.0, self.skill_timer - dt)
        self.invuln = max(0.0, self.invuln - dt)
        self.attack_anim = max(0.0, self.attack_anim - dt)
        self.mp = min(self.max_mp, self.mp + self.mp_regen * dt)
        for w in self.weapons:
            w.tick(dt)
        for name in list(self.buffs):
            self.buffs[name][0] -= dt
            if self.buffs[name][0] <= 0:
                del self.buffs[name]
        if "bleed" in self.curses():
            self.bleed_timer += dt
            if self.bleed_timer >= 5.0:
                self.bleed_timer = 0.0
                if self.hp > 1:
                    self.hp -= 1
                    game.add_text(self.x, self.y - 20, "-1", (215, 70, 140))
        self.facing = 1 if math.cos(self.aim) >= 0 else -1
        self.do_move(dt, game)

    def do_move(self, dt, game):
        dx, dy = self.move_dir
        self.moving = bool(dx or dy)
        if self.moving:
            s = self.speed * self.speed_mult * game.terrain_mult(self) * dt
            self.move(dx * s, dy * s, game.dmap)

    # ---- 動作 ----
    def attack(self, game):
        fired = self.weapon.try_fire(self, game)
        if fired and "sword_qi" in self.buffs:  # 遺物「劍氣」
            mx, my = self.weapon.muzzle(self, self.aim)
            game.projectiles.append(SwordWave(mx, my, self.aim, self.relic_power() * 0.6,
                                              team="player", owner=self))
        return fired

    @property
    def skill_cooldown_now(self):
        return self.skill_cooldown * self.skill_cd_mult * (0.8 if self.has_resonance("skill") else 1)

    def use_skill(self, game):
        if self.skill_timer > 0:
            return False
        if self.cast_skill(game):
            self.skill_timer = self.skill_cooldown_now
            if self.skill_sound:
                sfx.play(self.skill_sound)
            self.trigger("on_skill", game)
            return True
        return False

    def deal_damage(self, target, amount, game, proc=True):
        """玩家所有傷害的入口：決定暴擊，命中後觸發 on_hit / on_crit（proc=False 的遺物傷害不觸發）。"""
        crit = random.random() < self.crit_chance
        if proc and self.guaranteed_crits > 0:
            self.guaranteed_crits -= 1
            crit = True
        dmg = target.take_damage(amount * (self.crit_mult() if crit else 1), game, source=self, crit=crit)
        if proc and dmg:
            self.trigger("on_hit", game, target, dmg, crit)
            if crit:
                self.trigger("on_crit", game, target, dmg)
        return dmg

    def on_kill(self, game, monster):
        heal = self.lifesteal + (1 if self.has_resonance("kill") else 0)
        if heal:
            healed = self.heal(heal)
            if healed:
                game.add_text(self.x, self.y - 20, f"+{healed}", (120, 220, 120))
        self.trigger("on_kill", game, monster)

    def cast_skill(self, game):
        """回傳 True 表示技能成功施放。子類別必須覆寫。"""
        raise NotImplementedError

    def swap_weapon(self):
        if len(self.weapons) > 1:
            self.current = (self.current + 1) % len(self.weapons)
            self.attack_anim = 0.0

    def swap_slot(self):
        """手上滿了的時候，新武器要換掉哪一格：優先換目前這把，詛咒武器丟不掉。None = 沒有能換的。"""
        if len(self.weapons) < MAX_WEAPONS:
            return len(self.weapons)
        order = [self.current] + [i for i in range(len(self.weapons)) if i != self.current]
        return next((i for i in order if not self.weapons[i].curse), None)

    def merge_target(self, weapon):
        """手上可以拿 weapon 當升星素材的武器（星數最高的優先）；沒有就回傳 None。"""
        held = [w for w in self.weapons if w.can_absorb(weapon)]
        return max(held, key=lambda w: (w.stars, w.tier), default=None)

    def pickup_text(self, weapon):
        """站在武器旁邊時的提示文字。"""
        target = self.merge_target(weapon)
        if target is None:
            return f"E 撿起 {weapon.describe()}"
        if target.max_starred:
            return f"E 分解 {weapon.name}（{target.name} 已滿星，換成 {self.salvage_gold(weapon)} 金幣）"
        nxt = target.copies + 1
        if nxt >= target.copies_needed:
            return f"E 升星 {target.name} → {'★' * (target.stars + 1)}"
        return f"E 升星素材 {target.name}（{nxt}/{target.copies_needed}）"

    @staticmethod
    def salvage_gold(weapon):
        return 10 + 15 * weapon.tier

    def pick_weapon(self, weapon, game):
        """撿起武器；同種類的重複武器會拿來升星，否則手上已滿就把一把武器丟在地上交換。
        回傳 False 表示撿不起來。"""
        target = self.merge_target(weapon)
        if target is not None:
            if target.max_starred:
                amount = round(self.salvage_gold(weapon) * self.gold_gain_mult())
                self.gold += amount
                game.add_text(self.x, self.y - 20, f"+{amount}", YELLOW)
                game.log(f"{target.name} 已滿星，{weapon.name} 分解成 {amount} 金幣", YELLOW)
                sfx.play("coin")
            elif target.absorb():
                game.add_text(self.x, self.y - 24, f"★{target.stars}", YELLOW)
                game.log(f"{target.name} 升星了！傷害 {target.power:.0f}", YELLOW)
                sfx.play("buy")
            else:
                game.log(f"{target.name} 升星進度 {target.copies}/{target.copies_needed}", target.color)
                sfx.play("pickup")
            return True
        slot = self.swap_slot()
        if slot is None:
            game.hint("詛咒武器丟不掉！")
            return False
        if slot < len(self.weapons):
            old = self.weapons[slot]
            old.x, old.y = self.x, self.y
            game.items.append(old)
            self.weapons[slot] = weapon
        else:
            self.weapons.append(weapon)
        self.current = slot
        weapon.timer = 0.0
        game.log(f"撿起了 {weapon.name}", weapon.color)
        sfx.play("pickup")
        if weapon.curse:
            game.log(f"詛咒纏上了你：{weapon.curse_text}", weapon.color)
            sfx.play("deal")
        return True

    def take_damage(self, amount, game, source=None, crit=False):
        if self.invuln > 0:
            return 0
        if "fragile" in self.curses():
            amount += 1
        dmg = super().take_damage(amount, game, source, crit)
        self.invuln = 0.7
        game.shake(4)
        sfx.play("hurt")
        if not self.is_alive:
            if self.revives > 0:  # 天賦「不死鳥」
                self.revives -= 1
                sfx.play("revive")
                self.hp = self.max_hp // 2
                self.invuln = 2.0
                game.effects.append(Ring(self.x, self.y - HAND, 40, (255, 140, 40)))
                game.log("不死鳥之力讓你復活了！", (255, 140, 40))
            else:
                game.death_cause = getattr(source, "name", "未知")
        return dmg

    def gain_xp(self, amount, game):
        self.xp += amount
        while self.xp >= self.xp_to_next:
            self.xp -= self.xp_to_next
            self.level += 1
            self.max_hp += 3
            self.hp = min(self.max_hp, self.hp + 3)
            self.max_mp += 5
            self.damage_mult += 0.08
            game.log(f"升級！{self.name} 達到 Lv{self.level}（攻擊力提升）", YELLOW)
            sfx.play("levelup")
            game.add_text(self.x, self.y - 26, "LEVEL UP", YELLOW)

    # ---- 繪製 ----
    def draw(self, surf, cam):
        if self.invuln > 0 and int(self.invuln * 16) % 2:
            return  # 無敵時間閃爍
        aiming_up = math.sin(self.aim) < -0.3
        if aiming_up:
            self.weapon.draw_held(surf, cam, self)
        super().draw(surf, cam)
        if not aiming_up:
            self.weapon.draw_held(surf, cam, self)

    # ---- 存檔 ----
    def to_dict(self):
        d = super().to_dict()
        d.update(name=self.name, level=self.level, xp=self.xp, gold=self.gold, kills=self.kills,
                 mp=round(self.mp, 2), max_mp=self.max_mp, skill_timer=round(self.skill_timer, 2),
                 weapons=[w.to_dict() for w in self.weapons], current=self.current,
                 talents=self.talents, relics=self.relics, relic_state=self.relic_state,
                 buffs={k: [round(v[0], 2), v[1]] for k, v in self.buffs.items()},
                 bleed_timer=round(self.bleed_timer, 2),
                 stats={k: getattr(self, k) for k in self.STAT_FIELDS})
        return d

    STAT_FIELDS = ["damage_mult", "defense", "crit_chance", "mp_regen", "speed_mult", "cooldown_mult",
                   "skill_cd_mult", "extra_shots", "pierce", "lifesteal", "gold_mult", "revives",
                   "guaranteed_crits"]

    def load_state(self, d):
        super().load_state(d)
        self.name, self.level, self.xp = d["name"], d["level"], d["xp"]
        self.gold, self.kills = d["gold"], d["kills"]
        self.mp, self.max_mp = d["mp"], d["max_mp"]
        self.skill_timer = d["skill_timer"]
        self.weapons = [Entity.from_dict(w) for w in d["weapons"]]
        self.current = d["current"]
        self.talents = list(d["talents"])
        self.relics = list(d.get("relics", []))
        self.relic_state = {k: dict(v) for k, v in d.get("relic_state", {}).items()}
        self.buffs = {k: list(v) for k, v in d.get("buffs", {}).items()}
        self.bleed_timer = d.get("bleed_timer", 0.0)
        for k, v in d["stats"].items():
            setattr(self, k, v)


class Warrior(Player):
    class_name = "戰士"
    description = "血厚、受到的傷害 -1"
    anim_name = "knight_m"
    base_hp = 30
    defense = 1
    speed = 72
    start_weapon = Sword
    skill_name = "旋風斬"
    skill_desc = "對周圍所有敵人造成大量傷害並擊退，同時擋掉附近的子彈（冷卻 5 秒）"
    skill_cooldown = 5.0
    skill_sound = "whirl"
    radius_skill = 38

    def cast_skill(self, game):
        r = self.radius_skill
        game.effects.append(Ring(self.x, self.y - HAND, r, ORANGE))
        game.effects.append(Ring(self.x, self.y - HAND, r * 0.6, (255, 255, 255)))
        for m in list(game.monsters):
            if m.active and self.distance_to(m) <= r + m.radius:
                self.deal_damage(m, 12 * self.damage_mult, game)
                m.knockback(self.angle_to(m), 260)
        for p in game.projectiles:
            if p.team != "player" and p.destructible and math.hypot(p.x - self.x, p.y - self.y) <= r:
                p.dead = True
        game.shake(3)
        return True


class Mage(Player):
    class_name = "法師"
    description = "MP 多且回復快，擅長範圍魔法"
    anim_name = "wizzard_m"
    base_hp = 20
    base_mp = 120
    mp_regen = 6.0
    start_weapon = Staff
    skill_name = "奧術新星"
    skill_desc = "消耗 25 MP，向四周發射 12 顆火球（冷卻 4 秒）"
    skill_cooldown = 4.0
    skill_sound = "nova"
    skill_cost = 25

    def cast_skill(self, game):
        if self.mp < self.skill_cost:
            game.hint("MP 不足！")
            return False
        self.mp -= self.skill_cost
        for i in range(12):
            a = math.tau * i / 12
            game.projectiles.append(Fireball(self.x, self.y - HAND, a, 6 * self.damage_mult,
                                             team="player", owner=self))
        game.effects.append(Ring(self.x, self.y - HAND, 20, PURPLE))
        return True


class Rogue(Player):
    class_name = "盜賊"
    description = "移動快、25% 機率暴擊（2 倍傷害）"
    anim_name = "elf_m"
    base_hp = 24
    base_mp = 50
    speed = 88
    start_weapon = Daggers
    skill_name = "暗影衝刺"
    skill_desc = "朝移動方向快速衝刺，衝刺中無敵（冷卻 1.8 秒）"
    skill_cooldown = 1.8
    skill_sound = "dash"
    crit_chance = 0.25
    dash_speed = 380

    def __init__(self, x, y, name="勇者"):
        super().__init__(x, y, name)
        self.dash_timer = 0.0
        self.dash_dir = (1.0, 0.0)

    def cast_skill(self, game):
        dx, dy = self.move_dir
        if not (dx or dy):
            dx, dy = math.cos(self.aim), math.sin(self.aim)
        self.dash_dir = (dx, dy)
        self.dash_timer = 0.16
        self.invuln = max(self.invuln, 0.3)
        return True

    def do_move(self, dt, game):
        if self.dash_timer > 0:
            self.dash_timer -= dt
            self.moving = True
            self.move(self.dash_dir[0] * self.dash_speed * dt,
                      self.dash_dir[1] * self.dash_speed * dt, game.dmap)
            game.effects.append(Particle(self.x, self.y - 5, (90, 200, 120), 20))
            return
        super().do_move(dt, game)

    def draw(self, surf, cam):
        if self.dash_timer > 0:  # 衝刺時不閃爍
            saved, self.invuln = self.invuln, 0
            super().draw(surf, cam)
            self.invuln = saved
            return
        super().draw(surf, cam)


PLAYER_CLASSES = [Warrior, Mage, Rogue]
