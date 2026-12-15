"""Boss：每 5 層出現一次，有兩個階段，以「狀態機」輪流施放招式。

    Monster
    └── Boss                通用的 Boss 框架：階段切換、招式排程、血條、減少擊退
        ├── DemonLord       深淵炎魔（第 5、15、25… 層）：每個招式是一個 do_<狀態>() 方法
        └── Necromancer     死靈法師（第 10、20、30… 層）

深淵炎魔：近身型，彈幕 + 衝撞
    第一階段：環形彈幕、扇形連射、衝撞
    第二階段（HP ≤ 50%）：速度變快、彈幕更密，加入螺旋彈幕與召喚小怪
死靈法師：遠程型，會和玩家保持距離，重點是「手下要優先處理」
    第一階段：追蹤骷髏頭、骨刺（地上預警圈）、喚醒亡者、瞬移 + 環形彈
    第二階段：數量變多，加入「吸取」——把場上的手下全部吸收，每隻回復 6% HP
"""
import math
import random

import pygame

import sfx
from config import TILE, MONSTER_HP_MULT, BOSS_HP_MULT, BOSS_DAMAGE_BONUS, BOSS_IDLE_MULT
from effects import Ring, Beam
from monsters import Monster, Goblin, Slime, Zombie, SkeletonArcher
from projectiles import Orb, Skull, BoneSpike


class Boss(Monster):
    is_boss = True
    title = "Boss"
    phase_threshold = 0.5
    patterns = {1: [], 2: []}

    def __init__(self, x, y, depth=1, room_id=None):
        super().__init__(x, y, depth, room_id)
        level = max(1, depth // 5)      # 第幾次遇到 Boss
        self.max_hp = round(self.base_hp * MONSTER_HP_MULT * BOSS_HP_MULT * (1 + 0.6 * (level - 1)))
        self.damage += BOSS_DAMAGE_BONUS + (level - 1)
        self.hp = self.max_hp
        self.phase = 1
        self.state = "idle"
        self.state_timer = 1.5
        self.last_pattern = None

    def knockback(self, angle, force):
        super().knockback(angle, force * 0.15)   # Boss 很重，幾乎推不動

    def think(self, dt, game):
        if self.phase == 1 and self.hp <= self.max_hp * self.phase_threshold:
            self.enter_phase2(game)
        self.state_timer -= dt
        getattr(self, f"do_{self.state}")(dt, game)

    def set_state(self, state, duration):
        if state == "idle":
            duration *= BOSS_IDLE_MULT     # 招式之間的空檔縮短
        self.state = state
        self.state_timer = duration

    def next_pattern(self):
        options = [p for p in self.patterns[self.phase] if p != self.last_pattern]
        self.last_pattern = random.choice(options)
        return self.last_pattern

    def enter_phase2(self, game):
        self.phase = 2
        self.set_state("idle", 1.0)
        game.effects.append(Ring(self.x, self.y - 12, 60, (255, 80, 40)))
        game.burst(self.x, self.y - 12, (255, 120, 40), 30)
        game.shake(6)
        sfx.play("boss_rage")
        game.log(f"{self.name} 憤怒了！", (255, 90, 60))

    def do_idle(self, dt, game):
        """空檔：慢慢走向玩家，碰到就造成傷害；時間到就換下一招。"""
        if self.in_attack_range(game):
            if self.attack_timer <= 0:
                self.melee(game)
        elif self.distance_to(game.player) > 50:
            self.chase(dt, game)
        if self.state_timer <= 0:
            self.start_pattern(self.next_pattern(), game)

    def start_pattern(self, name, game):
        raise NotImplementedError

    def to_dict(self):
        d = super().to_dict()
        d["phase"] = self.phase
        return d

    def load_state(self, d):
        super().load_state(d)
        self.phase = d["phase"]


class DemonLord(Boss):
    name = "深淵炎魔"
    title = "深淵炎魔 ─ 地底的守門者"
    anim_name = "big_demon"
    sprite_scale = 2          # 素材是 32x36，Boss 放大兩倍
    pathfinder = "astar"
    base_hp = 420
    base_damage = 4
    speed = 30
    xp_value = 60
    hw, hh = 12, 7
    radius = 18
    attack_range = 4
    patterns = {1: ["ring", "spread", "charge"],
                2: ["ring", "spread", "charge", "spiral", "summon"]}

    def __init__(self, x, y, depth=1, room_id=None):
        super().__init__(x, y, depth, room_id)
        self.charge_angle = 0.0
        self.bursts_left = 0
        self.spiral_angle = 0.0
        self.fire_timer = 0.0

    @property
    def rage(self):
        return self.phase == 2

    def tint(self):
        return (255, 140, 140) if self.rage else None   # 第二階段整隻變紅

    def shoot(self, game, angle, speed=None):
        orb = Orb(self.x, self.y - 20, angle, self.damage - 1, team="enemy", owner=self)
        if speed:
            orb.speed = speed
        game.projectiles.append(orb)
        sfx.play("enemy_shot")

    def start_pattern(self, name, game):
        if name == "ring":
            n = 24 if self.rage else 16
            offset = random.uniform(0, math.tau)
            for i in range(n):
                self.shoot(game, offset + math.tau * i / n)
            game.shake(2)
            self.set_state("idle", 1.4 if self.rage else 2.0)
        elif name == "spread":
            self.bursts_left = 4 if self.rage else 3
            self.fire_timer = 0
            self.set_state("spread", 99)
        elif name == "charge":
            sfx.play("warn")
            self.set_state("windup", 0.6 if self.rage else 0.8)
        elif name == "spiral":
            self.spiral_angle = random.uniform(0, math.tau)
            self.set_state("spiral", 2.6)
        elif name == "summon":
            minions = sum(1 for m in game.monsters if m.room_id == self.room_id and m is not self)
            for i in range(max(0, min(3, 6 - minions))):
                a = math.tau * i / 3
                cls = random.choice([Goblin, Slime])
                m = cls(self.x + math.cos(a) * 30, self.y + math.sin(a) * 20, self.depth, self.room_id)
                if m.collides_at(m.x, m.y, game.dmap):
                    m.x, m.y = self.x, self.y
                m.active = True
                game.monsters.append(m)
                game.burst(m.x, m.y - 6, (255, 120, 40), 10)
            game.log(f"{self.name}召喚了手下！", (255, 140, 60))
            sfx.play("summon")
            self.set_state("idle", 1.5)

    # ---- 各招式 ----
    def do_spread(self, dt, game):
        self.fire_timer -= dt
        if self.fire_timer <= 0:
            base = self.angle_to(game.player)
            for i in range(5):
                self.shoot(game, base + math.radians((i - 2) * 13), speed=130)
            self.bursts_left -= 1
            self.fire_timer = 0.35
            if self.bursts_left <= 0:
                self.set_state("idle", 1.4 if self.rage else 1.8)

    def do_windup(self, dt, game):
        self.charge_angle = self.angle_to(game.player)  # 蓄力時鎖定玩家方向
        self.facing = 1 if math.cos(self.charge_angle) >= 0 else -1
        if self.state_timer <= 0:
            self.set_state("charge", 1.0)

    def do_charge(self, dt, game):
        speed = 290 if self.rage else 240
        ox, oy = self.x, self.y
        self.move(math.cos(self.charge_angle) * speed * dt, math.sin(self.charge_angle) * speed * dt,
                  game.dmap)
        self.moving = True
        p = game.player
        if self.distance_to(p) < self.radius + p.radius + 2 and self.attack_timer <= 0:
            self.attack_timer = 0.6
            if self.deal_damage(p, self.damage + 2, game):
                p.knockback(self.charge_angle, 300)
        moved = math.hypot(self.x - ox, self.y - oy)
        if moved < speed * dt * 0.5:  # 撞牆 → 暈眩
            game.shake(5)
            game.burst(self.x, self.y - 8, (200, 180, 160), 14)
            sfx.play("boss_stun")
            self.set_state("stunned", 1.4)
        elif self.state_timer <= 0:
            self.set_state("idle", 1.0)

    def do_stunned(self, dt, game):
        if self.state_timer <= 0:
            self.set_state("idle", 0.6)

    def do_spiral(self, dt, game):
        self.fire_timer -= dt
        if self.fire_timer <= 0:
            for k in range(3):
                self.shoot(game, self.spiral_angle + math.tau * k / 3, speed=110)
            self.spiral_angle += 0.32
            self.fire_timer = 0.09
        if self.state_timer <= 0:
            self.set_state("idle", 1.5)

    # ---- 外觀 ----
    def draw(self, surf, cam):
        warning = self.state == "windup" and int(self.state_timer * 12) % 2 == 0
        if warning:
            self.flash = max(self.flash, 0.01)
        super().draw(surf, cam)
        if self.state == "windup":  # 衝撞預警線
            sx, sy = self.x - cam[0], self.y - 8 - cam[1]
            ex = sx + math.cos(self.charge_angle) * 80
            ey = sy + math.sin(self.charge_angle) * 80
            pygame.draw.line(surf, (255, 80, 60), (sx, sy), (ex, ey), 1)
        if self.state == "stunned":
            for i in range(3):
                a = self.anim * 5 + i * 2.1
                surf.fill((255, 240, 120), (round(self.x - cam[0] + math.cos(a) * 14),
                                            round(self.y - cam[1] - self.draw_h + math.sin(a) * 4), 2, 2))


class Necromancer(Boss):
    name = "死靈法師"
    title = "死靈法師 ─ 亡者的牧人"
    anim_name = "necromancer"
    sprite_scale = 2          # 素材是 16x23，放大兩倍
    pathfinder = "astar"
    base_hp = 300
    base_damage = 3
    speed = 34
    xp_value = 70
    hw, hh = 8, 6
    radius = 13
    attack_range = 4
    keep_away = 70            # 玩家太近就後退
    max_minions = 6
    drain_heal = 0.06         # 吸取：每隻手下回復最大 HP 的比例
    patterns = {1: ["skulls", "spikes", "raise", "blink"],
                2: ["skulls", "spikes", "raise", "blink", "drain"]}

    def __init__(self, x, y, depth=1, room_id=None):
        super().__init__(x, y, depth, room_id)
        self.spikes_left = 0
        self.fire_timer = 0.0

    @property
    def rage(self):
        return self.phase == 2

    def tint(self):
        return (215, 255, 220) if self.rage else None   # 第二階段帶著綠色死氣

    def minions(self, game):
        return [m for m in game.monsters if m.room_id == self.room_id and m is not self]

    def do_idle(self, dt, game):
        """空檔：和玩家保持距離（太近就退，太遠就追），被貼身時也會打人。"""
        p = game.player
        d = self.distance_to(p)
        if self.in_attack_range(game) and self.attack_timer <= 0:
            self.melee(game)
        if d < self.keep_away:
            self.step_toward(2 * self.x - p.x, 2 * self.y - p.y, dt, game)
        elif d > 150:
            self.chase(dt, game)
        else:
            self.facing = 1 if p.x >= self.x else -1
        if self.state_timer <= 0:
            self.start_pattern(self.next_pattern(), game)

    def start_pattern(self, name, game):
        if name == "skulls":
            n = 5 if self.rage else 3
            base = self.angle_to(game.player)
            for i in range(n):
                a = base + math.radians((i - (n - 1) / 2) * 28)
                game.projectiles.append(Skull(self.x, self.y - 24, a, max(2, self.damage - 2),
                                              team="enemy", owner=self))
            sfx.play("enemy_shot")
            self.set_state("idle", 1.4 if self.rage else 1.9)
        elif name == "spikes":
            self.spikes_left = 6 if self.rage else 4
            self.fire_timer = 0.0
            self.set_state("spikes", 99)
        elif name == "raise":
            self.raise_dead(game, 4 if self.rage else 3)
            self.set_state("idle", 1.6)
        elif name == "blink":
            sfx.play("teleport")
            self.set_state("fade", 0.45)
        elif name == "drain":
            if not self.minions(game):      # 沒有手下可以吸 → 改成召喚
                self.start_pattern("raise", game)
                return
            game.log(f"{self.name}正在吸取手下的生命！快打倒它們！", (150, 255, 170))
            sfx.play("drain")
            self.set_state("drain", 1.6)

    # ---- 各招式 ----
    def raise_dead(self, game, count):
        count = max(0, min(count, self.max_minions - len(self.minions(game))))
        for i in range(count):
            a = math.tau * i / max(1, count) + random.uniform(-0.3, 0.3)
            cls = SkeletonArcher if random.random() < 0.3 else Zombie
            m = cls(self.x + math.cos(a) * 34, self.y + math.sin(a) * 24, self.depth, self.room_id)
            if m.collides_at(m.x, m.y, game.dmap):
                m.x, m.y = self.x, self.y
            m.active = True
            game.monsters.append(m)
            game.burst(m.x, m.y - 6, (120, 255, 150), 10)
        if count:
            game.log(f"{self.name}喚醒了亡者！", (150, 255, 170))
            sfx.play("summon")

    def do_spikes(self, dt, game):
        """骨刺：每 0.4 秒在玩家腳下（稍微預判移動方向）放一個預警圈，0.85 秒後刺出。"""
        self.fire_timer -= dt
        if self.fire_timer <= 0:
            p = game.player
            lead_x, lead_y = p.move_dir[0] * 18, p.move_dir[1] * 18
            spots = [(p.x + lead_x, p.y + lead_y)]
            if self.rage:
                a = random.uniform(0, math.tau)
                spots += [(p.x + math.cos(a) * 26, p.y + math.sin(a) * 26),
                          (p.x - math.cos(a) * 26, p.y - math.sin(a) * 26)]
            for x, y in spots:
                game.projectiles.append(BoneSpike(x, y, 0, self.damage, team="enemy", owner=self))
            sfx.play("warn")
            self.spikes_left -= 1
            self.fire_timer = 0.4
            if self.spikes_left <= 0:
                self.set_state("idle", 1.2)

    def do_fade(self, dt, game):
        """瞬移：消失一下，出現在競技場裡離玩家夠遠的位置，然後放一圈彈幕。"""
        if self.state_timer > 0:
            return
        arena = game.dmap.rooms[self.room_id]
        p = game.player
        spots = [c for c in arena.cells(inset=2) if game.dmap.is_walkable(*c)]
        far = [c for c in spots if math.hypot(c[0] * TILE - p.x, c[1] * TILE - p.y) > 100] or spots
        tx, ty = random.choice(far)
        game.burst(self.x, self.y - 16, (120, 255, 150), 14)
        self.x, self.y = tx * TILE + TILE / 2, ty * TILE + TILE / 2
        game.burst(self.x, self.y - 16, (120, 255, 150), 14)
        n = 12 if self.rage else 8
        offset = random.uniform(0, math.tau)
        for i in range(n):
            game.projectiles.append(Orb(self.x, self.y - 20, offset + math.tau * i / n, max(2, self.damage - 2),
                                        team="enemy", owner=self))
        self.set_state("idle", 1.0)

    def do_drain(self, dt, game):
        minions = self.minions(game)
        for m in minions:
            game.effects.append(Beam(m, self))
        if self.state_timer > 0:
            return
        healed = 0
        for m in minions:  # 還活著的手下全部被吸收
            game.monsters.remove(m)
            game.burst(m.x, m.y - 6, (120, 255, 150), 10)
            healed += self.heal(round(self.max_hp * self.drain_heal))
        if healed:
            game.add_text(self.x, self.y - 40, f"+{healed}", (120, 255, 150))
            game.effects.append(Ring(self.x, self.y - 16, 30, (120, 255, 150)))
        self.set_state("idle", 1.2)

    # ---- 外觀 ----
    def draw(self, surf, cam):
        if self.state == "fade" and int(self.state_timer * 20) % 2 == 0:
            return  # 瞬移前閃爍
        super().draw(surf, cam)
        if self.state == "drain":  # 吸取時頭上有綠色漩渦
            for i in range(6):
                a = self.anim * 6 + i * math.tau / 6
                surf.fill((120, 255, 150), (round(self.x - cam[0] + math.cos(a) * 16),
                                            round(self.y - cam[1] - self.draw_h / 2 + math.sin(a) * 8), 2, 2))


BOSS_ORDER = [DemonLord, Necromancer]   # 第 1、3、5… 次 Boss 是炎魔，第 2、4、6… 次是死靈法師


def boss_for_depth(depth, every=5):
    return BOSS_ORDER[(depth // every - 1) % len(BOSS_ORDER)]
