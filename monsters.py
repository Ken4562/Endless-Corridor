"""怪物：Monster 基底類別負責 AI，子類別設定數值、尋路演算法、外觀，特殊行為再覆寫 think()。

AI 流程（即時制）：
- 玩家進入房間前怪物是「沉睡」狀態（active = False），不會動也不會被打到。
- 啟動後：離玩家很近且看得到 → 直接走過去；否則每隔 repath_interval 秒
  用 BFS 或 A* 在格子地圖上重新計算到玩家所在格子的路徑，再沿著路徑平滑移動。
- 進入攻擊距離就攻擊（有冷卻時間）。

    Monster
    ├── Goblin          BFS，速度快
    ├── Slime           BFS，死亡時分裂成兩隻小史萊姆（覆寫 on_death）
    │   └── SmallSlime  不會再分裂
    ├── Orc             A*，近戰傷害高
    ├── SkeletonArcher  A*，保持距離、有視線就射箭（覆寫 think）；ranged = True，沼澤房不會變慢
    ├── Ogre            A*，體型大，定期放出一圈震波彈（覆寫 think）
    ├── Zombie          死靈法師召喚的殭屍
    └── Mimic           賭博商人的神秘箱開出來的擬態怪（覆寫外觀與 on_death）
"""
import math
import random

import sfx
import sprites
from config import TILE, MONSTER_HP_MULT
from entity import Character, draw_held
from items import Gold
from los import has_line_of_sight
from pathfinding import ALGORITHMS
from projectiles import HAND, EnemyArrow, Orb


class Monster(Character):
    xp_value = 3
    ranged = False             # 遠程怪：沼澤房不受影響
    pathfinder = "astar"
    speed = 45
    base_damage = 2
    attack_range = 6           # 與玩家邊緣距離多近時可以攻擊
    attack_cooldown = 1.0
    repath_interval = 0.35

    def __init__(self, x, y, depth=1, room_id=None):
        super().__init__(x, y)
        self.depth = depth
        self.max_hp = round(self.base_hp * MONSTER_HP_MULT * (1 + 0.3 * (depth - 1)))
        self.hp = self.max_hp
        self.damage = self.base_damage + (depth - 1) // 2
        self.room_id = room_id
        self.active = False
        self.path = []            # 目前的路徑（格子座標）
        self.explored = 0         # 上次尋路展開的節點數
        self.repath_timer = random.uniform(0, self.repath_interval)
        self.attack_timer = random.uniform(0.5, 1.2)

    # ---- 每幀更新 ----
    def update(self, dt, game):
        self.update_physics(dt, game)
        self.moving = False
        if not self.active or not game.player.is_alive:
            return
        self.attack_timer -= dt
        self.repath_timer -= dt
        self.think(dt, game)

    def take_damage(self, amount, game, source=None, crit=False):
        dmg = super().take_damage(amount, game, source, crit)
        sfx.play("crit" if crit else "hit")
        return dmg

    def in_attack_range(self, game):
        p = game.player
        return self.distance_to(p) <= self.attack_range + p.radius + self.radius

    def think(self, dt, game):
        """預設行為：追上玩家並近戰攻擊。"""
        p = game.player
        if self.in_attack_range(game):
            self.facing = 1 if p.x >= self.x else -1
            if self.attack_timer <= 0:
                self.melee(game)
        else:
            self.chase(dt, game)

    def melee(self, game):
        p = game.player
        self.attack_timer = self.attack_cooldown
        if self.deal_damage(p, self.damage, game):
            p.knockback(self.angle_to(p), 120)

    # ---- 尋路 ----
    def chase(self, dt, game):
        p = game.player
        if self.distance_to(p) < 30 and has_line_of_sight(game.dmap, self.tile, p.tile):
            self.path = []
            self.step_toward(p.x, p.y, dt, game)
            return
        if self.repath_timer <= 0 or not self.path:
            self.repath(game)
        self.follow_path(dt, game)

    def repath(self, game):
        algo = ALGORITHMS[self.pathfinder]
        self.path, self.explored = algo(self.tile, game.player.tile, game.dmap.is_walkable)
        self.repath_timer = self.repath_interval

    def follow_path(self, dt, game):
        while self.path:
            tx, ty = self.path[0]
            cx, cy = tx * TILE + TILE / 2, ty * TILE + TILE / 2
            if math.hypot(cx - self.x, cy - self.y) < 2:
                self.path.pop(0)
                continue
            self.step_toward(cx, cy, dt, game)
            return

    def step_toward(self, tx, ty, dt, game, speed=None):
        a = math.atan2(ty - self.y, tx - self.x)
        s = (speed or self.speed) * game.terrain_mult(self) * dt
        self.move(math.cos(a) * s, math.sin(a) * s, game.dmap)
        self.facing = 1 if math.cos(a) >= 0 else -1
        self.moving = True

    def on_death(self, game):
        """死亡時呼叫，回傳要新增的怪物（預設沒有）。"""
        return []

    def body_offset(self):
        if not self.active:  # 沉睡時緩慢呼吸
            return -abs(math.sin(self.anim * 2)) * 1
        return super().body_offset()

    # ---- 存檔 ----
    def to_dict(self):
        d = super().to_dict()
        d.update(depth=self.depth, damage=self.damage, active=self.active, room_id=self.room_id)
        return d

    def load_state(self, d):
        super().load_state(d)
        self.depth, self.damage = d["depth"], d["damage"]
        self.active, self.room_id = d["active"], d["room_id"]


class Goblin(Monster):
    name = "哥布林"
    anim_name = "goblin"
    pathfinder = "bfs"
    base_hp = 10
    base_damage = 2
    speed = 58
    xp_value = 3
    attack_cooldown = 0.8


class Slime(Monster):
    name = "黏液蟲"
    anim_name = "slug"
    pathfinder = "bfs"
    base_hp = 16
    base_damage = 2
    speed = 32
    xp_value = 4
    splits = True

    def on_death(self, game):
        if not self.splits:
            return []
        children = []
        for dx in (-4, 4):
            s = SmallSlime(self.x + dx, self.y, self.depth, self.room_id)
            s.active = True
            s.knockback(0 if dx > 0 else math.pi, 120)
            children.append(s)
        return children


class SmallSlime(Slime):
    name = "小黏液蟲"
    anim_name = "tiny_slug"
    base_hp = 5
    speed = 50
    xp_value = 1
    hw, hh = 3, 2
    radius = 4
    splits = False


class Orc(Monster):
    name = "獸人"
    anim_name = "orc_warrior"
    pathfinder = "astar"
    base_hp = 24
    base_damage = 4
    speed = 40
    xp_value = 6
    attack_cooldown = 1.1


class SkeletonArcher(Monster):
    name = "骷髏弓手"
    anim_name = "skelet"
    pathfinder = "astar"
    base_hp = 12
    base_damage = 3
    speed = 40
    xp_value = 5
    attack_cooldown = 1.6
    ranged = True
    keep_away = 40       # 太近就後退
    shoot_range = 130
    aim = 0.0            # 弓指向的角度

    def think(self, dt, game):
        p = game.player
        d = self.distance_to(p)
        self.aim = self.angle_to(p)
        sees = has_line_of_sight(game.dmap, self.tile, p.tile)
        if d < self.keep_away:
            self.path = []
            self.step_toward(2 * self.x - p.x, 2 * self.y - p.y, dt, game)  # 反方向後退
        elif sees and d <= self.shoot_range:
            self.path = []
            self.facing = 1 if p.x >= self.x else -1
            if self.attack_timer <= 0:
                self.attack_timer = self.attack_cooldown
                a = math.atan2(p.y - self.y, p.x - self.x) + random.uniform(-0.08, 0.08)
                game.projectiles.append(EnemyArrow(self.x, self.y - HAND, a, self.damage,
                                                   team="enemy", owner=self))
                sfx.play("enemy_shot")
        else:
            self.chase(dt, game)

    def draw(self, surf, cam):
        super().draw(surf, cam)
        draw_held(surf, cam, self, sprites.get("rot:weapon_bow"), self.aim)


class Ogre(Monster):
    name = "食人魔"
    anim_name = "ogre"
    pathfinder = "astar"
    base_hp = 60
    base_damage = 5
    speed = 28
    xp_value = 20
    hw, hh = 7, 5
    radius = 9
    attack_cooldown = 1.4
    wave_interval = 3.5

    def __init__(self, x, y, depth=1, room_id=None):
        super().__init__(x, y, depth, room_id)
        self.wave_timer = 2.0

    def think(self, dt, game):
        self.wave_timer -= dt
        if self.wave_timer <= 0:
            self.wave_timer = self.wave_interval
            for i in range(12):
                a = math.tau * i / 12
                game.projectiles.append(Orb(self.x, self.y - 8, a, max(2, self.damage - 2),
                                            team="enemy", owner=self))
            sfx.play("wave")
            game.shake(2)
        super().think(dt, game)


class Zombie(Monster):
    name = "殭屍"
    anim_name = "tiny_zombie"
    pathfinder = "bfs"
    base_hp = 9
    base_damage = 2
    speed = 36
    xp_value = 2


class Mimic(Monster):
    """偽裝成寶箱的怪物：素材只有 3 張「張嘴」影格，所以自己挑圖。"""
    name = "擬態怪"
    pathfinder = "astar"
    base_hp = 26
    base_damage = 3
    speed = 52
    xp_value = 8
    attack_cooldown = 0.9

    def current_image(self):
        i = 2 if self.moving and int(self.anim * 8) % 2 else (1 if self.moving else 0)
        return sprites.get(f"chest_mimic_open_anim_f{i}", flip=self.facing < 0, white=self.flash > 0)

    def on_death(self, game):  # 擬態怪肚子裡有金幣
        for _ in range(5):
            game.items.append(Gold(self.x + random.uniform(-10, 10), self.y + random.uniform(-6, 6), self.depth))
        return []
