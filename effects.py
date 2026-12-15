"""視覺特效（不影響遊戲邏輯，也不存檔）。

    Effect
    ├── Particle      受擊、死亡時噴出的小方塊
    ├── Slash         近戰揮砍的弧線
    ├── Ring          向外擴散的圓環（旋風斬、爆炸、震波）
    ├── Lightning     連鎖閃電的折線（遺物「連鎖閃電」）
    ├── Beam          死靈法師吸取手下生命的光束
    └── FloatingText  飄起來的傷害數字（畫在放大後的螢幕上）
"""
import math
import random

import pygame


class Effect:
    ttl = 0.3

    def __init__(self):
        self.t = 0.0

    @property
    def dead(self):
        return self.t >= self.ttl

    def update(self, dt):
        self.t += dt

    def draw(self, surf, cam):
        pass


class Particle(Effect):
    def __init__(self, x, y, color, speed=70):
        super().__init__()
        a = random.uniform(0, math.tau)
        v = random.uniform(0.3, 1.0) * speed
        self.x, self.y = x, y
        self.vx, self.vy = math.cos(a) * v, math.sin(a) * v
        self.color = color
        self.ttl = random.uniform(0.2, 0.45)

    def update(self, dt):
        super().update(dt)
        self.x += self.vx * dt
        self.y += self.vy * dt
        self.vx *= 0.9
        self.vy *= 0.9

    def draw(self, surf, cam):
        size = 2 if self.t < self.ttl * 0.6 else 1
        pygame.draw.rect(surf, self.color, (round(self.x - cam[0]), round(self.y - cam[1]), size, size))


class Slash(Effect):
    ttl = 0.12

    def __init__(self, owner, angle, reach, color, arc=120):
        super().__init__()
        self.owner, self.angle, self.reach, self.color = owner, angle, reach, color
        self.arc = math.radians(arc)

    def draw(self, surf, cam):
        ox, oy = self.owner.x - cam[0], self.owner.y - 6 - cam[1]
        progress = self.t / self.ttl
        outer, inner = [], []
        for i in range(9):
            a = self.angle - self.arc / 2 + self.arc * i / 8
            outer.append((ox + math.cos(a) * self.reach, oy + math.sin(a) * self.reach))
            inner.append((ox + math.cos(a) * self.reach * 0.55, oy + math.sin(a) * self.reach * 0.55))
        color = self.color if progress < 0.5 else (255, 255, 255)
        pygame.draw.lines(surf, color, False, outer, 2)
        pygame.draw.lines(surf, color, False, inner, 1)


class Ring(Effect):
    ttl = 0.25

    def __init__(self, x, y, radius, color):
        super().__init__()
        self.x, self.y, self.radius, self.color = x, y, radius, color

    def draw(self, surf, cam):
        r = max(1, int(self.radius * self.t / self.ttl))
        pygame.draw.circle(surf, self.color, (round(self.x - cam[0]), round(self.y - cam[1])), r, 2)


class Lightning(Effect):
    ttl = 0.22

    def __init__(self, points, color=(170, 210, 255)):
        super().__init__()
        self.points, self.color = points, color

    def draw(self, surf, cam):
        pts = []
        for (x1, y1), (x2, y2) in zip(self.points, self.points[1:]):
            pts.append((x1, y1))
            for k in (1, 2, 3):  # 每一段中間加幾個隨機抖動的點，看起來像閃電
                f = k / 4
                pts.append((x1 + (x2 - x1) * f + random.uniform(-4, 4), y1 + (y2 - y1) * f + random.uniform(-4, 4)))
        pts.append(self.points[-1])
        pts = [(x - cam[0], y - cam[1]) for x, y in pts]
        pygame.draw.lines(surf, (255, 255, 255) if self.t < 0.08 else self.color, False, pts, 2)


class Beam(Effect):
    """從 src 連到 dst 的光束（兩端都是會移動的實體）。"""
    ttl = 0.1

    def __init__(self, src, dst, color=(150, 255, 170)):
        super().__init__()
        self.src, self.dst, self.color = src, dst, color

    def draw(self, surf, cam):
        a = (self.src.x - cam[0], self.src.y - 8 - cam[1])
        b = (self.dst.x - cam[0], self.dst.y - 20 - cam[1])
        pygame.draw.line(surf, self.color, a, b, 1)


class FloatingText(Effect):
    ttl = 0.7

    def __init__(self, x, y, text, color):
        super().__init__()
        self.x, self.y, self.text, self.color = x + random.uniform(-3, 3), y, text, color

    def update(self, dt):
        super().update(dt)
        self.y -= 25 * dt
