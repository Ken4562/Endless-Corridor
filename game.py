"""遊戲主控：狀態機（選單 / 遊戲中 / 暫停 / 存讀檔 / 結算 / 排行榜）與即時更新流程。

每一幀（update）：
    讀取操作 → 玩家更新 → 怪物 AI 更新 → 怪物互相推開 → 投射物 → 道具拾取
    → 處理死亡 → 房間鎖門 / 開門（含變異規則、限時房計時）→ 攝影機

天賦選擇畫面（state = "talent"）：選項是數值天賦與遺物混合，另外可以「重抽」（花金幣，每次漲價）
或「跳過」（拿金幣）。遺物欄滿了還選遺物，會進入 "relic_replace" 畫面挑一個丟掉。
"""
import math
import random
import time

import pygame

import leaderboard
import save_system
import sfx
from config import (MAP_W, MAP_H, TILE, VIEW_W, VIEW_H, SCALE, NUM_SAVE_SLOTS, BOSS_EVERY,
                    SHOP_FLOORS, EVENT_FLOORS, MAX_RELICS, TIMED_ROOM_SECONDS,
                    WHITE, YELLOW, RED, GREY, GREEN, ORANGE)
from dungeon import generate_dungeon, generate_boss_floor, DungeonMap
from effects import Particle, FloatingText, Ring
from entity import Entity
from events import EVENT_KINDS
from items import Gold, HealthPotion, ShopItem
from meta import Profile, UPGRADES, souls_for
from player import PLAYER_CLASSES
from projectiles import HAND
from spawner import (populate, populate_boss, setup_shop, setup_event, assign_variants, spawn_monsters,
                     room_reward, boss_reward, tile_center, VARIANTS)
from talents import roll_choices, grant
from weapons import Weapon

SWAMP_SLOW = 0.55     # 沼澤房的移動速度倍率

MAIN_MENU = ["開始新遊戲", "讀取存檔", "局外強化", "排行榜", "離開遊戲"]
PAUSE_MENU = ["繼續遊戲", "存檔", "讀檔", "全螢幕", "音樂", "音效", "回主選單"]
VOLUME_STEP = 0.1


class Controls:
    

    def __init__(self, move=(0.0, 0.0), aim=None, fire=False):
        self.move = move      # 正規化後的移動方向
        self.aim = aim        # 滑鼠在世界中的座標
        self.fire = fire      # 是否按住攻擊


class Game:
    def __init__(self):
        self.running = True
        self.state = "menu"
        self.menu_index = 0
        self.notice = None
        self.slot_mode = "save"
        self.slot_return = "menu"
        self.pending_class = None
        self.name_text = ""
        self.final_rank = None
        self.final_entry = None
        self.souls_earned = 0
        self.profile = Profile()
        self.talent_choices = []
        self.talent_after = "resume"
        self.talent_mode = "mixed"   # mixed：天賦 + 1 個遺物；relic：全部是遺物（惡魔契約、大神秘箱）
        self.reroll_count = 0
        self.pending_relic = None    # 遺物欄滿了時，等著換進來的遺物
        self.display_toggle = None   # 由 main.py 設定：切換全螢幕的函式（測試時沒有視窗就是 None）
        self.music = None            # 由 main.py 設定：MusicPlayer（沒有音效裝置時是 None）
        self.toast = None            # 任何畫面都會顯示的小提示（音量）：(文字, 消失時間)
        self.reset_run()

    def reset_run(self):
        self.player = None
        self.dmap = None
        self.monsters = []
        self.items = []
        self.projectiles = []
        self.effects = []
        self.texts = []
        self.depth = 1
        self.run_seed = 0
        self.floor_seed = 0
        self.messages = []
        self.room_cleared = []
        self.active_room = None
        self.shop_room = None
        self.death_cause = "未知"
        self.cam = [0.0, 0.0]
        self.shake_amt = 0.0
        self.hint_msg = None
        self.banner = None           # 進入變異房時畫面中央的大字
        self.play_time = 0.0
        self.room_variants = []      # 每個房間的變異規則（None / dark / swamp / mirror / timed）
        self.room_timer = 0.0        # 限時房剩餘秒數
        self.pending_spawns = 0      # 遺物「戰利品」：下一個房間要多放幾隻怪
        self.event_room = None
        self.event_kind = None

    # ================= 共用工具 =================
    def log(self, text, color=WHITE):
        self.messages.append((text, tuple(color), time.time()))
        del self.messages[:-50]

    def hint(self, text):
        """畫面中央的紅字提示，附錯誤音效（同一句還掛在畫面上時不重複響，例如按住攻擊但 MP 不足）。"""
        now = time.time()
        if not (self.hint_msg and self.hint_msg[0] == text and now < self.hint_msg[1]):
            sfx.play("error")
        self.hint_msg = (text, now + 1.0)

    def flash(self, text):
        self.notice = (text, time.time() + 2.0)

    def add_text(self, x, y, text, color):
        self.texts.append(FloatingText(x, y, text, color))

    def burst(self, x, y, color, n=6):
        for _ in range(n):
            self.effects.append(Particle(x, y, color))

    def shake(self, amount):
        self.shake_amt = max(self.shake_amt, amount)

    @property
    def camera(self):
        sx = random.uniform(-self.shake_amt, self.shake_amt)
        sy = random.uniform(-self.shake_amt, self.shake_amt)
        return (round(self.cam[0] + sx), round(self.cam[1] + sy))

    def screen_to_world(self, sx, sy):
        return sx / SCALE + self.cam[0], sy / SCALE + self.cam[1]

    def stairs_room(self):
        return self.dmap.room_at(*self.dmap.stairs)

    def portal_open(self):
        return self.room_cleared[self.stairs_room()]

    @property
    def is_boss_floor(self):
        return self.depth % BOSS_EVERY == 0

    def active_boss(self):
        return next((m for m in self.monsters if getattr(m, "is_boss", False) and m.active), None)

    def nearby_interactable(self):
        """附近可以按 E 互動的武器或商品（取最近的）。"""
        p = self.player
        best = None
        for it in self.items:
            if isinstance(it, (Weapon, ShopItem)) and p.distance_to(it) < 16:
                if best is None or p.distance_to(it) < p.distance_to(best):
                    best = it
        return best

    def room_center(self, idx):
        return tile_center(self.dmap.rooms[idx].center)

    def current_rule(self):
        """目前所在（且門鎖著）的房間的變異規則。"""
        if self.active_room is None or self.active_room >= len(self.room_variants):
            return None
        return self.room_variants[self.active_room]

    def terrain_mult(self, ent):
        """沼澤房：玩家與近戰怪物變慢，遠程怪不受影響。"""
        if self.current_rule() == "swamp" and not getattr(ent, "ranged", False):
            return SWAMP_SLOW
        return 1.0

    def at_portal(self):
        sx, sy = tile_center(self.dmap.stairs)
        return math.hypot(self.player.x - sx, self.player.y - sy) < 14

    # ================= 開局 / 樓層 =================
    def start_new_game(self, player_cls, name):
        self.reset_run()
        self.run_seed = random.randrange(1, 1_000_000)
        self.player = player_cls(0, 0, name)
        self.profile.apply_to(self.player)       # 局外強化
        self.new_floor()
        self.log(f"{name}（{player_cls.class_name}）踏入了地牢！清空房間、找到傳送門往下走", YELLOW)
        self.state = "playing"

    def new_floor(self):
        self.floor_seed = self.run_seed * 100 + self.depth
        rng = random.Random(self.floor_seed * 31 + 7)
        self.items, self.projectiles, self.effects, self.texts = [], [], [], []
        self.active_room = None
        self.shop_room = None
        self.event_room = self.event_kind = None
        self.room_timer = 0.0
        if self.is_boss_floor:
            self.dmap = generate_boss_floor(MAP_W, MAP_H, self.floor_seed)
            self.monsters, self.room_cleared = populate_boss(self.dmap, self.depth)
            self.room_variants = [None] * len(self.dmap.rooms)
            self.log("強大的氣息從前方傳來……", ORANGE)
        else:
            self.dmap = generate_dungeon(MAP_W, MAP_H, self.floor_seed)
            self.monsters, self.room_cleared = populate(self.dmap, self.depth, rng)
            if self.depth % BOSS_EVERY in SHOP_FLOORS:
                self.shop_room, self.items = setup_shop(self.dmap, self.depth, rng,
                                                        self.monsters, self.room_cleared)
                self.log("這層有商人！（小地圖黃框）", YELLOW)
            elif self.depth % BOSS_EVERY in EVENT_FLOORS:
                kind = rng.choice(list(EVENT_KINDS))
                self.event_room, self.items = setup_event(self.dmap, self.depth, rng, self.monsters,
                                                          self.room_cleared, kind)
                if self.event_room is not None:
                    self.event_kind = kind
                    self.log(EVENT_KINDS[kind][3], EVENT_KINDS[kind][1])
            self.room_variants = assign_variants(self.dmap, self.depth, rng, self.monsters, self.room_cleared)
            if any(self.room_variants):
                self.log("這層的某些房間有奇怪的規則……", (190, 170, 230))
        self.player.x, self.player.y = tile_center(self.dmap.rooms[0].center)
        self.snap_camera()

    def descend(self):
        """走進傳送門：先選天賦，再前往下一層。"""
        self.offer_talents(after="descend")

    def do_descend(self):
        self.depth += 1
        sfx.play("portal")
        healed = self.player.heal(self.player.max_hp // 5)
        self.new_floor()
        self.log(f"來到地下第 {self.depth} 層" + (f"，回復 {healed} HP" if healed else ""), YELLOW)

    # ================= 天賦 / 遺物選擇 =================
    def offer_talents(self, after, mode="mixed"):
        self.talent_after = after
        self.talent_mode = mode
        self.reroll_count = 0
        self.talent_choices = roll_choices(self.player, self.profile.talent_choices, mode)
        if self.talent_choices:
            self.go("talent")
        elif after == "descend":
            self.do_descend()

    @property
    def reroll_cost(self):
        return round((10 + 5 * self.depth) * 1.5 ** self.reroll_count)

    @property
    def skip_gold(self):
        """跳過可以拿的金幣（用 HP 換來的遺物選擇跳過就什麼都沒有，避免把 HP 換成金幣）。"""
        return 15 + 5 * self.depth if self.talent_mode == "mixed" else 0

    def reroll_talents(self):
        p = self.player
        if p.gold < self.reroll_cost:
            self.flash(f"金幣不夠，重抽需要 {self.reroll_cost} 金幣")
            return False
        p.gold -= self.reroll_cost
        sfx.play("buy")
        self.reroll_count += 1
        self.talent_choices = roll_choices(p, self.profile.talent_choices, self.talent_mode)
        self.menu_index = 0
        return True

    def skip_talents(self):
        if self.skip_gold:
            self.player.gold += self.skip_gold
            sfx.play("coin")
            self.log(f"跳過選擇，獲得 {self.skip_gold} 金幣", YELLOW)
        self.finish_choice()

    def choose_talent(self, index):
        choice = self.talent_choices[index]
        if choice.is_relic:
            if len(self.player.relics) >= MAX_RELICS:
                self.pending_relic = choice
                self.go("relic_replace")
                return
            self.player.add_relic(choice, self)
        else:
            grant(self.player, choice, self)
        sfx.play("talent")
        self.finish_choice()

    def replace_relic(self, index):
        """遺物欄滿了：丟掉第 index 個，換成 pending_relic。"""
        self.player.remove_relic(index, self)
        self.player.add_relic(self.pending_relic, self)
        sfx.play("talent")
        self.pending_relic = None
        self.finish_choice()

    def finish_choice(self):
        self.talent_choices = []
        self.pending_relic = None
        if self.talent_after == "descend":
            self.do_descend()
        self.go("playing")

    def interact(self):
        """E 鍵：撿武器、購買商品 / 簽契約 / 開箱，或使用傳送門。"""
        it = self.nearby_interactable()
        if isinstance(it, ShopItem):
            if it.buy(self.player, self) and it.sold_out and it in self.items:
                self.items.remove(it)
        elif it:
            if self.player.pick_weapon(it, self):
                self.items.remove(it)
        elif self.at_portal():
            if self.portal_open():
                self.descend()
            else:
                self.hint("先擊敗這個房間的怪物！")

    # ================= 每幀更新 =================
    def update(self, dt, controls):
        if self.state != "playing":
            return
        self.play_time += dt
        p = self.player
        dx, dy = controls.move
        if self.current_rule() == "mirror":  # 鏡像房：上下左右都反轉
            dx, dy = -dx, -dy
        p.move_dir = (dx, dy)
        if controls.aim:
            p.aim = math.atan2(controls.aim[1] - (p.y - HAND), controls.aim[0] - p.x)
        if controls.fire:
            p.attack(self)
        p.update(dt, self)

        for m in self.monsters:
            m.update(dt, self)
        self.separate_monsters()

        for pr in self.projectiles:
            pr.update(dt, self)
        self.projectiles = [pr for pr in self.projectiles if not pr.dead]

        for it in list(self.items):
            it.update(dt, self)
            if it.auto_pickup and p.distance_to(it) < p.radius + it.radius:
                if it.on_pickup(p, self):
                    self.items.remove(it)

        for m in [m for m in self.monsters if not m.is_alive]:
            self.kill_monster(m)

        for e in self.effects + self.texts:
            e.update(dt)
        self.effects = [e for e in self.effects if not e.dead]
        self.texts = [e for e in self.texts if not e.dead]

        self.update_rooms(dt)
        self.update_camera(dt)
        if not p.is_alive:
            self.on_player_death()

    def separate_monsters(self):
        """怪物太靠近時互相推開，避免疊在一起。"""
        act = [m for m in self.monsters if m.active]
        for i, a in enumerate(act):
            for b in act[i + 1:]:
                d = a.distance_to(b)
                min_d = a.radius + b.radius - 2
                if 0 < d < min_d:
                    push = (min_d - d) / 2
                    ang = a.angle_to(b)
                    a.move(-math.cos(ang) * push, -math.sin(ang) * push, self.dmap)
                    b.move(math.cos(ang) * push, math.sin(ang) * push, self.dmap)

    def kill_monster(self, m):
        if m not in self.monsters:  # 已經跟著 Boss 一起消失了
            return
        self.monsters.remove(m)
        self.burst(m.x, m.y - 6, (240, 240, 240), 12)
        self.player.kills += 1
        sfx.play("boss_die" if getattr(m, "is_boss", False) else "kill")
        self.player.on_kill(self, m)
        self.player.gain_xp(m.xp_value, self)
        if getattr(m, "is_boss", False):
            self.burst(m.x, m.y - 12, (255, 140, 40), 60)
            self.effects.append(Ring(m.x, m.y - 12, 80, (255, 200, 80)))
            self.shake(8)
            self.log(f"擊敗了 {m.name}！", YELLOW)
            # Boss 死亡時手下一起消失
            for minion in [x for x in self.monsters if x.room_id == m.room_id]:
                self.monsters.remove(minion)
                self.burst(minion.x, minion.y - 6, (240, 240, 240), 8)
        if random.random() < 0.5:
            self.items.append(Gold(m.x, m.y, self.depth))
        if random.random() < 0.06:
            self.items.append(HealthPotion(m.x + 4, m.y, self.depth))
        self.monsters.extend(m.on_death(self))

    def update_rooms(self, dt=0.0):
        p = self.player
        if self.active_room is None:
            idx = self.dmap.room_at(*p.tile, inset=1)
            if idx is not None and not self.room_cleared[idx]:
                self.enter_room(idx)
            return
        idx = self.active_room
        if self.current_rule() == "timed":
            before = self.room_timer
            self.room_timer -= dt
            if self.room_timer < 5 and int(before) != int(self.room_timer):  # 最後 5 秒倒數聲
                sfx.play("tick")
            if self.room_timer <= 0:
                self.end_timed_room(idx)
        if not any(m.room_id == idx for m in self.monsters):
            self.clear_room(idx)

    def enter_room(self, idx):
        """走進還沒清空的房間：鎖門、喚醒怪物、套用變異規則。"""
        self.active_room = idx
        self.dmap.set_doors(idx, True)
        sfx.play("door")
        if self.pending_spawns and not self.is_boss_floor:  # 遺物「戰利品」的代價
            extra = spawn_monsters(self.dmap, idx, self.pending_spawns, self.depth, random.Random(),
                                   self.monsters, avoid=self.player.pos)
            self.log(f"戰利品的代價：多了 {len(extra)} 隻怪物！", ORANGE)
            self.pending_spawns = 0
        for m in self.monsters:
            if m.room_id == idx:
                m.active = True
        boss = self.active_boss()
        rule = self.current_rule()
        if boss:
            self.log(f"{boss.title} 出現了！", RED)
            sfx.play("boss_appear")
            self.shake(6)
        elif rule:
            name, desc, color = VARIANTS[rule]
            self.log(f"{name}：{desc}", color)
            self.banner = (name, desc, color, time.time() + 2.5)
            sfx.play("rule")
            if rule == "timed":
                self.room_timer = float(TIMED_ROOM_SECONDS)
            self.shake(2)
        else:
            self.log("門關上了！擊敗所有敵人", RED)
            self.shake(2)

    def end_timed_room(self, idx):
        """限時房時間到：剩下的怪物消散（不給經驗），房間算通過。"""
        for m in [m for m in self.monsters if m.room_id == idx]:
            self.monsters.remove(m)
            self.burst(m.x, m.y - 6, (250, 175, 70), 8)
        self.room_timer = 0.0
        self.log("撐過去了！剩下的怪物消散了", (250, 175, 70))

    def clear_room(self, idx):
        self.dmap.set_doors(idx, False)
        sfx.play("clear")
        self.room_cleared[idx] = True
        self.active_room = None
        if self.is_boss_floor:
            self.items += boss_reward(self.dmap, self.depth, random.Random())
        else:
            self.items += room_reward(self.dmap, idx, self.depth, random.Random())
            self.log("房間清空！門打開了", GREEN)
        self.player.trigger("on_room_clear", self, idx)
        if idx == self.stairs_room():
            self.log("傳送門啟動了，走過去按 E 前往下一層", YELLOW)

    def snap_camera(self):
        self.cam = [self.player.x - VIEW_W / 2, self.player.y - 8 - VIEW_H / 2]
        self.clamp_camera()

    def clamp_camera(self):
        self.cam[0] = max(0.0, min(self.cam[0], MAP_W * TILE - VIEW_W))
        self.cam[1] = max(0.0, min(self.cam[1], MAP_H * TILE - VIEW_H))

    def update_camera(self, dt):
        tx = self.player.x - VIEW_W / 2
        ty = self.player.y - 8 - VIEW_H / 2
        k = min(1.0, dt * 8)
        self.cam[0] += (tx - self.cam[0]) * k
        self.cam[1] += (ty - self.cam[1]) * k
        self.clamp_camera()
        self.shake_amt = max(0.0, self.shake_amt - dt * 20)

    def on_player_death(self):
        p = self.player
        p.hp = 0
        sfx.play("death")
        self.log(f"{p.name} 被 {self.death_cause} 擊敗了……", RED)
        self.final_entry = {
            "name": p.name, "class": p.class_name, "score": p.score(self.depth),
            "depth": self.depth, "level": p.level, "kills": p.kills, "gold": p.gold,
            "killed_by": self.death_cause, "date": time.strftime("%Y-%m-%d"),
        }
        self.final_rank = leaderboard.add_score(self.final_entry)
        self.souls_earned = souls_for(self.final_entry["score"])
        self.profile.add_souls(self.souls_earned)
        self.go("game_over")

    # ================= 輸入 =================
    def poll_controls(self):
        keys = pygame.key.get_pressed()
        dx = (keys[pygame.K_d] or keys[pygame.K_RIGHT]) - (keys[pygame.K_a] or keys[pygame.K_LEFT])
        dy = (keys[pygame.K_s] or keys[pygame.K_DOWN]) - (keys[pygame.K_w] or keys[pygame.K_UP])
        if dx and dy:
            dx, dy = dx * 0.7071, dy * 0.7071
        return Controls((float(dx), float(dy)), self.screen_to_world(*pygame.mouse.get_pos()),
                        pygame.mouse.get_pressed()[0])

    # ================= 存檔 =================
    def to_dict(self):
        p = self.player
        return {
            "summary": {"name": p.name, "class": p.class_name, "depth": self.depth, "level": p.level},
            "run_seed": self.run_seed, "floor_seed": self.floor_seed, "depth": self.depth,
            "play_time": round(self.play_time, 1),
            "map": self.dmap.to_dict(),
            "room_cleared": self.room_cleared, "active_room": self.active_room,
            "shop_room": self.shop_room,
            "event_room": self.event_room, "event_kind": self.event_kind,
            "room_variants": self.room_variants, "room_timer": round(self.room_timer, 2),
            "pending_spawns": self.pending_spawns,
            "player": p.to_dict(),
            "monsters": [m.to_dict() for m in self.monsters],
            "items": [i.to_dict() for i in self.items],
        }

    def load_from_dict(self, d):
        self.reset_run()
        self.run_seed, self.floor_seed = d["run_seed"], d["floor_seed"]
        self.depth, self.play_time = d["depth"], d["play_time"]
        self.dmap = DungeonMap.from_dict(d["map"])
        self.room_cleared, self.active_room = d["room_cleared"], d["active_room"]
        self.shop_room = d["shop_room"]
        self.event_room, self.event_kind = d.get("event_room"), d.get("event_kind")
        self.room_variants = d.get("room_variants") or [None] * len(self.dmap.rooms)
        self.room_timer = d.get("room_timer", 0.0)
        self.pending_spawns = d.get("pending_spawns", 0)
        self.player = Entity.from_dict(d["player"])
        self.monsters = [Entity.from_dict(m) for m in d["monsters"]]
        self.items = [Entity.from_dict(i) for i in d["items"]]
        self.snap_camera()

    # ================= 事件處理 =================
    def handle_event(self, e):
        if e.type == pygame.QUIT:
            self.running = False
            return
        if e.type == pygame.KEYDOWN and e.key == pygame.K_F11:  # 任何畫面都能切換全螢幕
            self.toggle_fullscreen()
            return
        if e.type == pygame.KEYDOWN and self.state != "name_input" and self.music_key(e.key):
            return
        getattr(self, f"on_{self.state}")(e)

    def nav_menu(self, e, count):
        if e.type != pygame.KEYDOWN:
            return None
        if e.key in (pygame.K_UP, pygame.K_w, pygame.K_LEFT, pygame.K_a):
            self.menu_index = (self.menu_index - 1) % count
            sfx.play("menu_move")
        elif e.key in (pygame.K_DOWN, pygame.K_s, pygame.K_RIGHT, pygame.K_d):
            self.menu_index = (self.menu_index + 1) % count
            sfx.play("menu_move")
        elif e.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
            sfx.play("menu_select")
            return self.menu_index
        return None

    def toggle_fullscreen(self):
        """切換全螢幕，並記在 profile.json，下次開遊戲維持同樣的設定。"""
        self.profile.fullscreen = not self.profile.fullscreen
        if self.display_toggle:
            self.display_toggle()
        self.profile.save()

    def toggle_sfx(self):
        self.profile.sfx_muted = not self.profile.sfx_muted
        self.profile.save()
        self.toast = ("音效：" + ("關" if self.profile.sfx_muted else "開"), time.time() + 1.5)

    def music_key(self, key):
        """M 音樂靜音、- / = 調音樂音量、N 音效開關（輸入名字時不攔截，免得打不了字）。
        回傳 True 表示按鍵已處理。"""
        if key == pygame.K_n:
            self.toggle_sfx()
            return True
        if self.music is None:
            return False
        if key == pygame.K_m:
            self.music.toggle_mute()
        elif key in (pygame.K_MINUS, pygame.K_KP_MINUS):
            self.music.change_volume(-VOLUME_STEP)
        elif key in (pygame.K_EQUALS, pygame.K_PLUS, pygame.K_KP_PLUS):
            self.music.change_volume(VOLUME_STEP)
        else:
            return False
        self.toast = (f"音樂：{self.music.label()}", time.time() + 1.5)
        return True

    def go(self, state):
        self.state = state
        self.menu_index = 0

    def open_slots(self, mode, return_state):
        self.slot_mode, self.slot_return = mode, return_state
        self.go("slots")

    def on_menu(self, e):
        idx = self.nav_menu(e, len(MAIN_MENU))
        if idx == 0:
            self.go("class_select")
        elif idx == 1:
            self.open_slots("load", "menu")
        elif idx == 2:
            self.profile.load()
            self.go("upgrades")
        elif idx == 3:
            self.final_rank = None
            self.go("leaderboard")
        elif idx == 4:
            self.running = False

    def on_upgrades(self, e):
        if e.type == pygame.KEYDOWN and e.key == pygame.K_ESCAPE:
            self.go("menu")
            return
        idx = self.nav_menu(e, len(UPGRADES) + 1)
        if idx is None:
            return
        if idx == len(UPGRADES):
            self.go("menu")
            return
        ok, msg = self.profile.buy(UPGRADES[idx][0])
        self.flash(msg)

    def on_talent(self, e):
        """選項後面接兩個按鈕：重抽（R）、跳過（X）。"""
        n = len(self.talent_choices)
        if e.type == pygame.KEYDOWN:
            if pygame.K_1 <= e.key < pygame.K_1 + n:
                self.choose_talent(e.key - pygame.K_1)
                return
            if e.key == pygame.K_r:
                self.reroll_talents()
                return
            if e.key == pygame.K_x:
                self.skip_talents()
                return
        idx = self.nav_menu(e, n + 2)
        if idx is None:
            return
        if idx < n:
            self.choose_talent(idx)
        elif idx == n:
            self.reroll_talents()
        else:
            self.skip_talents()

    def on_relic_replace(self, e):
        """遺物欄滿了：選一個要丟掉的，或放棄新遺物回到選擇畫面。"""
        n = len(self.player.relics)
        if e.type == pygame.KEYDOWN:
            if e.key == pygame.K_ESCAPE:
                self.pending_relic = None
                self.go("talent")
                return
            if pygame.K_1 <= e.key < pygame.K_1 + n:
                self.replace_relic(e.key - pygame.K_1)
                return
        idx = self.nav_menu(e, n + 1)
        if idx is None:
            return
        if idx < n:
            self.replace_relic(idx)
        else:
            self.pending_relic = None
            self.go("talent")

    def on_class_select(self, e):
        if e.type == pygame.KEYDOWN and e.key == pygame.K_ESCAPE:
            self.go("menu")
            return
        idx = self.nav_menu(e, len(PLAYER_CLASSES))
        if idx is not None:
            self.pending_class = PLAYER_CLASSES[idx]
            self.name_text = ""
            self.state = "name_input"
            pygame.key.start_text_input()

    def on_name_input(self, e):
        if e.type == pygame.TEXTINPUT:
            if len(self.name_text) < 12:
                self.name_text += e.text
        elif e.type == pygame.KEYDOWN:
            if e.key == pygame.K_BACKSPACE:
                self.name_text = self.name_text[:-1]
            elif e.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                pygame.key.stop_text_input()
                self.start_new_game(self.pending_class, self.name_text.strip() or "無名勇者")
            elif e.key == pygame.K_ESCAPE:
                pygame.key.stop_text_input()
                self.state = "class_select"

    def on_playing(self, e):
        if e.type == pygame.MOUSEBUTTONDOWN and e.button == 3:
            self.player.use_skill(self)
        if e.type != pygame.KEYDOWN:
            return
        k = e.key
        if k == pygame.K_SPACE:
            self.player.use_skill(self)
        elif k == pygame.K_q:
            self.player.swap_weapon()
        elif k == pygame.K_e:
            self.interact()
        elif k == pygame.K_F5:
            self.open_slots("save", "playing")
        elif k == pygame.K_F9:
            self.open_slots("load", "playing")
        elif k == pygame.K_ESCAPE:
            sfx.play("pause_in")
            self.go("pause")

    def on_pause(self, e):
        if e.type == pygame.KEYDOWN and e.key == pygame.K_ESCAPE:
            sfx.play("pause_out")
            self.go("playing")
            return
        idx = self.nav_menu(e, len(PAUSE_MENU))
        if idx == 0:
            sfx.play("pause_out")
            self.go("playing")
        elif idx == 1:
            self.open_slots("save", "pause")
        elif idx == 2:
            self.open_slots("load", "pause")
        elif idx == 3:
            self.toggle_fullscreen()
        elif idx == 4:
            if self.music:
                self.music.toggle_mute()
        elif idx == 5:
            self.toggle_sfx()
        elif idx == 6:
            self.reset_run()
            self.go("menu")

    def on_slots(self, e):
        if e.type == pygame.KEYDOWN and e.key == pygame.K_ESCAPE:
            self.go(self.slot_return)
            return
        idx = self.nav_menu(e, NUM_SAVE_SLOTS + 1)
        if idx is None:
            return
        if idx == NUM_SAVE_SLOTS:
            self.go(self.slot_return)
            return
        slot = idx + 1
        if self.slot_mode == "save":
            try:
                save_system.save_game(self, slot)
            except OSError as err:
                self.flash(f"存檔失敗：{err}")
                return
            self.log(f"已存檔到槽位 {slot}", YELLOW)
            self.go("playing")
        else:
            data = save_system.load_game(slot)
            if data is None:
                self.flash("這個槽位沒有可用的存檔")
                return
            self.load_from_dict(data)
            self.log(f"已讀取槽位 {slot} 的存檔", YELLOW)
            self.go("playing")

    def on_game_over(self, e):
        if e.type == pygame.KEYDOWN and e.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_ESCAPE):
            self.go("leaderboard")

    def on_leaderboard(self, e):
        if e.type == pygame.KEYDOWN and e.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_ESCAPE):
            self.reset_run()
            self.go("menu")
