"""投射物：

    Projectile          直線飛行，撞牆消失，碰到敵對陣營的角色造成傷害
    ├── Arrow           弓箭
    │   └── EnemyArrow  骷髏弓手的箭
    ├── Knife           飛刀
    ├── Fireball        火球：撞到東西會爆炸，範圍傷害（覆寫 hit / hit_wall）
    ├── Orb             食人魔的震波彈
    ├── Skull           死靈法師的追蹤骷髏頭（覆寫 update：會慢慢轉向玩家）
    ├── SwordWave       遺物「劍氣」：穿透所有敵人的月牙
    └── TimedBlast      不會飛、延遲一段時間後爆炸（覆寫 update）
        ├── Bomb        遺物「殘影炸彈」
        └── BoneSpike   死靈法師的骨刺：地上先出現預警圈，之後刺出

proc：投射物造成的傷害會不會觸發遺物的 on_hit / on_crit。遺物自己產生的子彈設成 False，
避免「命中 → 觸發 → 又命中 → 又觸發」無限連鎖。
destructible：能不能被近戰揮砍打掉（地上的骨刺打不掉）。
"""
import math

import pygame

import sfx
import sprites
from config import TILE
from effects import Ring
from entity import Entity

HAND = 6  # 投射物在「手的高度」飛行，比腳底高 6 像素


class Projectile(Entity):
    sprite = "rot:weapon_arrow"
    speed = 220
    radius = 3
    life = 1.5
    rotate = True
    color = (230, 230, 230)
    mult = None          # 顏色相乘（敵人的箭變紅）
    destructible = True

    def __init__(self, x, y, angle=0.0, damage=1, team="player", owner=None, pierce=0, proc=True):
        super().__init__(x, y)
        self.angle = angle
        self.damage = damage
        self.team = team
        self.owner = owner
        self.pierce = pierce     # 還能穿透幾個敵人
        self.proc = proc
        self.already_hit = set()
        self.age = 0.0

    def targets(self, game):
        if self.team == "player":
            return [m for m in game.monsters if m.active]
        return [game.player]

    def update(self, dt, game):
        self.age += dt
        if self.age >= self.life:
            self.dead = True
            return
        dist = self.speed * dt
        steps = max(1, math.ceil(dist / 4))  # 分小步移動，避免速度太快穿牆
        for _ in range(steps):
            self.x += math.cos(self.angle) * dist / steps
            self.y += math.sin(self.angle) * dist / steps
            if not game.dmap.is_walkable(int(self.x // TILE), int((self.y + HAND) // TILE)):
                self.hit_wall(game)
                return
            for t in self.targets(game):
                if id(t) in self.already_hit:
                    continue
                if math.hypot(t.x - self.x, t.y - HAND - self.y) < self.radius + t.radius:
                    self.already_hit.add(id(t))
                    self.hit(t, game)
                    if self.dead:
                        return

    def deal(self, target, game, amount=None):
        amount = self.damage if amount is None else amount
        if self.owner is not None:
            self.owner.deal_damage(target, amount, game, proc=self.proc)
        else:
            target.take_damage(amount, game)

    def hit(self, target, game):
        self.deal(target, game)
        target.knockback(self.angle, 70)
        game.burst(self.x, self.y, self.color, 5)
        if self.pierce > 0:
            self.pierce -= 1
        else:
            self.dead = True

    def hit_wall(self, game):
        self.dead = True
        game.burst(self.x, self.y, self.color, 3)

    def draw(self, surf, cam):
        img = sprites.get(self.sprite, mult=self.mult)
        if self.rotate:
            img = pygame.transform.rotate(img, -math.degrees(self.angle))
        surf.blit(img, (round(self.x - cam[0] - img.get_width() / 2),
                        round(self.y - cam[1] - img.get_height() / 2)))


class Arrow(Projectile):
    sprite = "rot:weapon_arrow"
    speed = 240


class EnemyArrow(Arrow):
    speed = 140
    color = (240, 90, 90)
    mult = (255, 120, 120)


class Knife(Projectile):
    sprite = "rot:weapon_knife"
    speed = 280
    life = 0.8


class Fireball(Projectile):
    sprite = "fireball"
    speed = 170
    radius = 4
    rotate = False
    color = (250, 150, 50)
    blast = 20

    def explode(self, game):
        self.dead = True
        sfx.play("explode")
        game.effects.append(Ring(self.x, self.y, self.blast, self.color))
        game.burst(self.x, self.y, self.color, 10)
        for t in self.targets(game):
            if math.hypot(t.x - self.x, t.y - HAND - self.y) <= self.blast + t.radius:
                self.deal(t, game)
                t.knockback(math.atan2(t.y - self.y, t.x - self.x), 100)

    def hit(self, target, game):
        self.explode(game)

    def hit_wall(self, game):
        self.explode(game)


class Orb(Projectile):
    sprite = "orb"
    speed = 95
    life = 3.0
    rotate = False
    color = (235, 80, 160)


class Skull(Projectile):
    """追蹤彈：每幀把角度往玩家的方向轉一點（轉向速度有限，所以繞圈跑可以甩掉）。"""
    sprite = "skull"
    speed = 72
    radius = 5
    life = 4.5
    rotate = False
    color = (200, 255, 200)
    turn_rate = 2.0      # 弧度 / 秒

    def update(self, dt, game):
        target = game.player
        want = math.atan2(target.y - HAND - self.y, target.x - self.x)
        diff = (want - self.angle + math.pi) % math.tau - math.pi
        self.angle += max(-self.turn_rate * dt, min(self.turn_rate * dt, diff))
        super().update(dt, game)


class SwordWave(Projectile):
    speed = 230
    radius = 6
    life = 0.45
    color = (170, 225, 255)

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("pierce", 99)
        super().__init__(*args, **kwargs)

    def draw(self, surf, cam):
        cx, cy = self.x - cam[0], self.y - cam[1]
        pts = []
        for i in range(7):
            a = self.angle - 1.1 + 2.2 * i / 6
            pts.append((cx + math.cos(a) * 7 - math.cos(self.angle) * 4,
                        cy + math.sin(a) * 7 - math.sin(self.angle) * 4))
        pygame.draw.lines(surf, self.color, False, pts, 2)
        pygame.draw.lines(surf, (255, 255, 255), False, pts[1:-1], 1)


class TimedBlast(Projectile):
    """放在地上不動，delay 秒後對 blast 半徑內的目標造成一次傷害，再停留 linger 秒給畫面看。"""
    destructible = False
    rotate = False
    delay = 1.0
    linger = 0.25
    blast = 20
    sound = "explode"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.exploded = False

    def update(self, dt, game):
        self.age += dt
        if not self.exploded and self.age >= self.delay:
            self.exploded = True
            self.explode(game)
        if self.age >= self.delay + self.linger:
            self.dead = True

    def explode(self, game):
        sfx.play(self.sound)
        game.effects.append(Ring(self.x, self.y, self.blast, self.color))
        game.burst(self.x, self.y, self.color, 12)
        for t in self.targets(game):
            if math.hypot(t.x - self.x, t.y - self.y) <= self.blast + t.radius:
                self.deal(t, game)
                t.knockback(math.atan2(t.y - self.y, t.x - self.x), 140)


class Bomb(TimedBlast):
    delay = 1.0
    blast = 32
    color = (255, 170, 60)
    sound = "bomb"

    def explode(self, game):
        super().explode(game)
        game.effects.append(Ring(self.x, self.y, self.blast * 0.6, (255, 255, 200)))
        game.shake(3)

    def draw(self, surf, cam):
        if self.exploded:
            return
        img = sprites.get(f"bomb_f{min(2, int(self.age / self.delay * 3))}")
        surf.blit(img, (round(self.x - cam[0] - 8), round(self.y - cam[1] - 13)))


class BoneSpike(TimedBlast):
    delay = 0.85
    linger = 0.35
    blast = 13
    color = (220, 220, 200)
    sound = "spike"

    def draw(self, surf, cam):
        x, y = round(self.x - cam[0]), round(self.y - cam[1])
        if not self.exploded:  # 預警圈：越接近爆發越亮
            k = self.age / self.delay
            c = (120 + int(120 * k), 40, 40)
            pygame.draw.circle(surf, c, (x, y), self.blast, 1)
            pygame.draw.circle(surf, c, (x, y), max(1, int(self.blast * k)), 1)
            return
        f = min(3, int((self.age - self.delay) / 0.05))
        img = sprites.get(f"floor_spikes_anim_f{f}")
        for dx, dy in ((-8, -8), (0, -8), (-8, 0), (0, 0), (-4, -14), (-4, 6)):
            surf.blit(img, (x + dx - 4, y + dy - 4))
