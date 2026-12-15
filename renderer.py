"""畫面繪製：與遊戲邏輯分開，只讀取 Game 的狀態來畫。

1. 世界（地圖、角色、子彈、特效）畫在低解析度畫布 self.world 上
2. 用最近鄰放大到視窗 → 像素風
3. 在視窗上直接畫 UI 與中文文字
"""
import math
import os
import time

import pygame

import leaderboard
import save_system
import sprites
from config import *  # noqa: F401,F403
from dungeon import WALL, DOOR, CRATE, STAIRS
from events import EVENT_KINDS
from game import MAIN_MENU, PAUSE_MENU
from items import ShopItem
from meta import UPGRADES
from player import PLAYER_CLASSES
from relics import RELICS_BY_NAME, TAGS, RESONANCE
from talents import TALENTS_BY_NAME
from spawner import tile_center, VARIANTS
from weapons import CURSES

LIGHT_RADIUS = 52     # 黑暗房的視野半徑（遊戲像素）
DARKNESS = (4, 3, 10)

FONT_FILES = [
    str(BASE_DIR / "assets" / "fonts" / "Cubic_11.ttf"),            # 俐方體 11 號（像素字型，OFL）
    "C:/Windows/Fonts/msjhbd.ttc",                                  # 找不到時改用微軟正黑體
    "C:/Windows/Fonts/msjh.ttc",
    "/System/Library/Fonts/PingFang.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
]
FONT_NAMES = "microsoftjhenghei,microsoftyahei,pingfangtc,notosanscjktc,notosanscjk,mingliu"

CONTROLS = "WASD 移動   滑鼠 瞄準 / 左鍵攻擊   空白 / 右鍵 技能   Q 換武器   E 撿起 / 購買 / 傳送門   F11 全螢幕   M 音樂   N 音效   Esc 選單"


VOID = (24, 18, 26)           # 牆外的黑暗
SHADE = pygame.Surface((TILE, 5), pygame.SRCALPHA)
SHADE.fill((0, 0, 0, 70))
BANNERS = ["wall_banner_red", "wall_banner_blue", "wall_banner_green", "wall_banner_yellow"]


def _hash(x, y):
    return (x * 73856093 ^ y * 19349663) % 1000


def floor_name(x, y):
    """大部分是 floor_1，少數換成有裂縫的地板，看起來比較自然。"""
    h = _hash(x, y)
    return "floor_1" if h < 900 else f"floor_{2 + h % 7}"


def wall_front_name(x, y):
    h = _hash(x, y)
    if h < 40:
        return BANNERS[h % 4]
    if h < 60:
        return "wall_hole_1" if h % 2 else "wall_hole_2"
    return "wall_mid"


def class_image(cls, flip=False):
    """職業的待機動畫影格（選單用）。"""
    return sprites.get(sprites.frame(cls.anim_name, "idle", time.time()), flip=flip)


def load_font(size):
    for path in FONT_FILES:
        if os.path.exists(path):
            return pygame.font.Font(path, size)
    return pygame.font.Font(pygame.font.match_font(FONT_NAMES), size)


class Renderer:
    def __init__(self, game, screen):
        self.game = game
        self.screen = screen
        self.world = pygame.Surface((VIEW_W, VIEW_H))
        self.fs = load_font(16)
        self.fm = load_font(22)
        self.fl = load_font(33)
        self.fxl = load_font(66)
        self.map_surf = None
        self.map_key = None
        self.cursor_visible = None
        self.light = None

    # ---------------- 小工具 ----------------
    def text(self, s, font, color, pos, center=False, right=False, shadow=True):
        surf = font.render(str(s), False, color)   # 像素字型不要反鋸齒
        rect = surf.get_rect()
        if center:
            rect.center = pos
        elif right:
            rect.topright = pos
        else:
            rect.topleft = pos
        if shadow:
            self.screen.blit(font.render(str(s), False, (0, 0, 0)), rect.move(2, 2))
        self.screen.blit(surf, rect)
        return rect

    def big(self, img, factor):
        return pygame.transform.scale(img, (img.get_width() * factor, img.get_height() * factor))

    def bar(self, x, y, w, h, value, maximum, color, label):
        pygame.draw.rect(self.screen, (10, 8, 16), (x - 3, y - 3, w + 6, h + 6))
        pygame.draw.rect(self.screen, (55, 50, 70), (x, y, w, h))
        fill = int(w * max(0, value) / maximum) if maximum else 0
        pygame.draw.rect(self.screen, color, (x, y, fill, h))
        pygame.draw.rect(self.screen, tuple(min(255, c + 60) for c in color), (x, y, fill, 3))
        self.text(f"{label} {int(value)}/{maximum}", self.fs, WHITE, (x + w // 2, y + h // 2), center=True)

    def box(self, w, h, shade=True):
        rect = pygame.Rect(0, 0, w, h)
        rect.center = (SCREEN_W // 2, SCREEN_H // 2)
        if shade:
            s = pygame.Surface((SCREEN_W, SCREEN_H), pygame.SRCALPHA)
            s.fill((0, 0, 0, 150))
            self.screen.blit(s, (0, 0))
        pygame.draw.rect(self.screen, (10, 8, 16), rect.inflate(12, 12))
        pygame.draw.rect(self.screen, PANEL_BG, rect)
        pygame.draw.rect(self.screen, (90, 80, 120), rect, 3)
        return rect

    def menu_list(self, options, top, selected, cx=SCREEN_W // 2, spacing=46):
        for i, opt in enumerate(options):
            sel = i == selected
            self.text(f"> {opt} <" if sel else opt, self.fl, YELLOW if sel else WHITE,
                      (cx, top + i * spacing), center=True)

    def notice(self):
        n = self.game.notice
        if n and time.time() < n[1]:
            self.text(n[0], self.fm, RED, (SCREEN_W // 2, SCREEN_H - 40), center=True)

    # ---------------- 主繪製 ----------------
    def draw(self):
        g = self.game
        want_cursor = g.state != "playing"
        if want_cursor != self.cursor_visible:
            pygame.mouse.set_visible(want_cursor)
            self.cursor_visible = want_cursor
        self.screen.fill(BG_COLOR)
        world_states = ("playing", "pause", "game_over", "talent", "relic_replace")
        if g.dmap and (g.state in world_states or (g.state == "slots" and g.slot_return != "menu")):
            self.draw_world()
            self.draw_hud()
        else:
            self.draw_backdrop()
        getattr(self, f"draw_{g.state}")()
        self.notice()
        if g.toast and time.time() < g.toast[1]:
            self.text(g.toast[0], self.fm, (150, 200, 255), (SCREEN_W // 2, SCREEN_H - 72), center=True)

    def draw_backdrop(self):
        """選單背景：暗色地板。"""
        for y in range(0, VIEW_H, TILE):
            for x in range(0, VIEW_W, TILE):
                self.world.blit(sprites.get(floor_name(x // TILE, y // TILE)), (x, y))
        dark = pygame.Surface((VIEW_W, VIEW_H), pygame.SRCALPHA)
        dark.fill((10, 8, 18, 200))
        self.world.blit(dark, (0, 0))
        pygame.transform.scale(self.world, (SCREEN_W, SCREEN_H), self.screen)

    # ---------------- 世界 ----------------
    def build_map(self):
        """整張地圖預先用素材包圖塊畫好一次（開關門時才重畫），每幀只要貼上看得到的部分。

        牆壁的畫法（3/4 俯視）：
        - 下方是地板的牆 → 畫磚牆正面 wall_mid（偶爾換成旗幟、破洞裝飾）
        - 正面牆的上一格 → 畫牆頂 wall_top_mid
        - 左右是地板的牆 → 畫細長的側牆邊
        - 上方是地板的牆（房間下緣）→ 把牆頂往上提，蓋在地板邊緣
        """
        d = self.game.dmap
        boss_floor = self.game.is_boss_floor
        surf = pygame.Surface((d.width * TILE, d.height * TILE))
        surf.fill(VOID)
        a = sprites.get
        for y in range(d.height):
            for x in range(d.width):
                t = d.tiles[y][x]
                pos = (x * TILE, y * TILE)
                if t == WALL:
                    if d.tile(x, y + 1) != WALL:
                        surf.blit(a(wall_front_name(x, y)), pos)
                        continue
                    if d.tile(x, y + 2) != WALL:
                        surf.blit(a("wall_top_mid"), pos)
                    if d.tile(x + 1, y) != WALL:
                        surf.blit(a("wall_outer_mid_left"), pos)
                    if d.tile(x - 1, y) != WALL:
                        surf.blit(a("wall_outer_mid_right"), pos)
                    if d.tile(x, y - 1) != WALL:
                        surf.blit(a("wall_top_mid"), (pos[0], pos[1] - 12))
                    continue
                surf.blit(a(floor_name(x, y)), pos)
                if t == DOOR:
                    surf.blit(a("floor_spikes_anim_f3"), pos)       # 鎖門 = 地刺升起
                elif t == STAIRS:
                    surf.blit(a("floor_stairs"), pos)
                elif t == CRATE:
                    if boss_floor:
                        surf.blit(a("column"), (pos[0], pos[1] - 32))  # Boss 競技場的石柱
                    else:
                        surf.blit(a("crate"), (pos[0], pos[1] - 8))
                if d.tile(x, y - 1) == WALL and t != CRATE:  # 牆壁底下的陰影
                    surf.blit(SHADE, pos)
        self.map_surf = surf
        self.map_key = (id(d), d.version)

    def draw_portal(self, cam):
        g = self.game
        cx, cy = tile_center(g.dmap.stairs)
        cx, cy = cx - cam[0], cy - cam[1]
        t = time.time()
        if g.portal_open():  # 樓梯上方有光點飄動
            for i in range(5):
                a = t * 2 + i * 1.3
                h = (t * 12 + i * 5) % 18
                self.world.fill((180, 220, 255), (int(cx + math.cos(a) * 6), int(cy + 4 - h), 1, 1))
        else:
            dark = pygame.Surface((TILE, TILE), pygame.SRCALPHA)
            dark.fill((0, 0, 0, 150))
            self.world.blit(dark, (cx - 8, cy - 8))

    def draw_world(self):
        g = self.game
        if self.map_key != (id(g.dmap), g.dmap.version):
            self.build_map()
        cam = g.camera
        rule = g.current_rule()
        self.world.fill((10, 8, 16))
        self.world.blit(self.map_surf, (-cam[0], -cam[1]))
        if rule == "swamp":
            self.draw_swamp(g.dmap.rooms[g.active_room], cam)
        self.draw_portal(cam)

        drawables = g.items + g.monsters + [g.player]
        for ent in sorted(drawables, key=lambda e: e.y):
            ent.draw(self.world, cam)
            if ent in g.monsters and ent.active and ent.hp < ent.max_hp:
                w = 12
                x, y = round(ent.x - cam[0] - w / 2), round(ent.y - cam[1] - ent.draw_h + 1)
                self.world.fill((40, 0, 0), (x, y, w, 2))
                self.world.fill(RED, (x, y, max(1, w * ent.hp // ent.max_hp), 2))
        if rule == "dark":   # 子彈與特效畫在黑暗上面，躲得掉才公平
            self.draw_darkness(cam)
        for pr in g.projectiles:
            pr.draw(self.world, cam)
        for e in g.effects:
            e.draw(self.world, cam)
        if rule == "mirror":
            self.draw_mirror_frame()

        pygame.transform.scale(self.world, (SCREEN_W, SCREEN_H), self.screen)

        for it in g.items:  # 商品價格（每種商品自己決定怎麼顯示：金幣 / HP 上限）
            if isinstance(it, ShopItem):
                sx, sy = (it.x - cam[0]) * SCALE, (it.y - cam[1] + 8) * SCALE
                label, color = it.price_label(g.player)
                self.text(label, self.fs, color, (sx, sy), center=True)

        for t in g.texts:  # 傷害數字畫在放大後的畫面，字才清楚
            sx, sy = (t.x - cam[0]) * SCALE, (t.y - cam[1]) * SCALE
            self.text(t.text, self.fm, t.color, (sx, sy), center=True)

    # ---------------- 房間變異規則的畫面 ----------------
    def draw_darkness(self, cam):
        """黑暗房：整個畫面蓋上黑色，只在玩家身邊挖一個漸層的洞。"""
        if self.light is None:
            r = LIGHT_RADIUS
            self.light = pygame.Surface((r * 2, r * 2), pygame.SRCALPHA)
            self.light.fill(DARKNESS + (255,))
            for k in range(r, 0, -1):  # 由外往內畫，越內圈越透明
                alpha = int(250 * (k / r) ** 2)
                pygame.draw.circle(self.light, DARKNESS + (alpha,), (r, r), k)
        p = self.game.player
        dark = pygame.Surface((VIEW_W, VIEW_H), pygame.SRCALPHA)
        dark.fill(DARKNESS + (250,))
        dark.blit(self.light, (round(p.x - cam[0] - LIGHT_RADIUS), round(p.y - 6 - cam[1] - LIGHT_RADIUS)),
                  special_flags=pygame.BLEND_RGBA_MIN)
        self.world.blit(dark, (0, 0))

    def draw_swamp(self, room, cam):
        """沼澤房：地板蓋一層綠色，加上會冒出來的泡泡。"""
        rect = pygame.Rect(room.x * TILE - cam[0], room.y * TILE - cam[1], room.w * TILE, room.h * TILE)
        mud = pygame.Surface(rect.size, pygame.SRCALPHA)
        mud.fill((50, 95, 35, 95))
        self.world.blit(mud, rect.topleft)
        t = time.time()
        for i in range(room.w * room.h // 6):
            h = _hash(i, room.x * 31 + room.y)
            phase = (t * 0.7 + h / 1000) % 1.0
            bx = rect.x + (h * 7) % rect.width
            by = rect.y + (h * 13) % rect.height
            size = 1 + int(phase * 3)
            pygame.draw.circle(self.world, (120, 190, 90), (bx, by), size, 1)

    def draw_mirror_frame(self):
        """鏡像房：畫面四周有閃爍的青色邊框。"""
        a = 0.5 + 0.5 * math.sin(time.time() * 5)
        color = (int(60 + 60 * a), int(160 + 60 * a), int(180 + 55 * a))
        pygame.draw.rect(self.world, color, (0, 0, VIEW_W, VIEW_H), 2)
        pygame.draw.rect(self.world, (40, 90, 110), (3, 3, VIEW_W - 6, VIEW_H - 6), 1)

    # ---------------- HUD ----------------
    def draw_hud(self):
        g, p = self.game, self.game.player
        self.bar(20, 18, 240, 22, p.hp, p.max_hp, (205, 50, 60), "HP")
        self.bar(20, 48, 240, 18, p.mp, p.max_mp, (60, 100, 220), "MP")
        self.bar(20, 74, 240, 12, p.xp, p.xp_to_next, (200, 160, 50), f"Lv{p.level}")
        coin = self.big(sprites.get("coin_anim_f0"), 3)
        self.screen.blit(coin, (20, 96))
        self.text(f"{p.gold}", self.fm, YELLOW, (48, 94))
        self.text(f"擊殺 {p.kills}", self.fm, WHITE, (110, 94))
        # 遺物（依流派上色）、共鳴、數值天賦
        x, y = 20, 124
        r = self.text(f"遺物 {len(p.relics)}/{MAX_RELICS}", self.fs, GREY, (x, y))
        x = r.right + 10
        for name in p.relics:
            rel = RELICS_BY_NAME[name]
            r = self.text(rel.name, self.fs, rel.color, (x, y))
            x = r.right + 10
            if x > 360:
                x, y = 20 + 70, y + 22
        res = [TAGS[t] for t in TAGS if p.has_resonance(t)]
        if res:
            y += 22
            x = 20
            for name, color, _ in res:
                r = self.text(f"◆{name}共鳴", self.fs, color, (x, y))
                x = r.right + 12
        counts = {}
        for name in p.talents:
            counts[name] = counts.get(name, 0) + 1
        x, y = 20, y + 24
        for name, n in counts.items():
            t = TALENTS_BY_NAME[name]
            label = t.name + (f"×{n}" if n > 1 else "")
            r = self.text(label, self.fs, t.color, (x, y))
            x = r.right + 12
            if x > 330:
                x, y = 20, y + 22

        boss = g.active_boss()
        if boss:
            self.draw_boss_bar(boss)
        else:
            floor = f"地下 {g.depth} 層" + ("  ─  Boss" if g.is_boss_floor else "")
            self.text(floor, self.fl, WHITE, (SCREEN_W // 2, 24), center=True)
            self.text(f"分數 {p.score(g.depth)}", self.fs, YELLOW, (SCREEN_W // 2, 50), center=True)
        self.draw_rule_hud()

        self.draw_minimap()
        self.draw_weapons()

        # 訊息（6 秒後淡出）
        now = time.time()
        recent = [m for m in g.messages if now - m[2] < 6][-4:]
        for i, (msg, color, _) in enumerate(recent):
            self.text(msg, self.fm, color, (20, SCREEN_H - 130 + i * 24))

        # 互動提示
        prompt = None
        w = g.nearby_interactable()
        if isinstance(w, ShopItem):
            prompt = (w.action_text(), w.price_label(p)[1])
        elif w:
            prompt = (p.pickup_text(w), w.color)
        elif g.at_portal():
            prompt = ("E 前往下一層", PURPLE) if g.portal_open() else ("傳送門尚未啟動", GREY)
        if prompt:
            cam = g.camera
            self.text(prompt[0], self.fm, prompt[1],
                      ((p.x - cam[0]) * SCALE, (p.y - cam[1] - 30) * SCALE), center=True)
        if g.hint_msg and now < g.hint_msg[1]:
            self.text(g.hint_msg[0], self.fl, RED, (SCREEN_W // 2, SCREEN_H // 2 + 80), center=True)

        self.text(CONTROLS, self.fs, (120, 115, 140), (SCREEN_W // 2, SCREEN_H - 14), center=True, shadow=False)

        if g.state == "playing":
            mx, my = pygame.mouse.get_pos()
            ch = self.big(sprites.get("crosshair"), 3)
            self.screen.blit(ch, (mx - ch.get_width() // 2, my - ch.get_height() // 2))

    def draw_rule_hud(self):
        """變異房：上方顯示規則（限時房顯示倒數），剛進房時畫面中央有大字。"""
        g = self.game
        rule = g.current_rule()
        if rule:
            name, desc, color = VARIANTS[rule]
            if rule == "timed":
                c = RED if g.room_timer < 5 and int(g.room_timer * 4) % 2 else color
                self.text(f"限時房  撐過 {max(0.0, g.room_timer):.1f} 秒", self.fl, c, (SCREEN_W // 2, 86), center=True)
            else:
                self.text(f"{name}：{desc}", self.fm, color, (SCREEN_W // 2, 78), center=True)
        b = g.banner
        if b and time.time() < b[3]:
            self.text(b[0], self.fxl, b[2], (SCREEN_W // 2, 230), center=True)
            self.text(b[1], self.fm, WHITE, (SCREEN_W // 2, 285), center=True)

    def draw_boss_bar(self, boss):
        w = 560
        x = (SCREEN_W - w) // 2
        self.text(boss.title, self.fm, (255, 150, 90), (SCREEN_W // 2, 22), center=True)
        pygame.draw.rect(self.screen, (10, 8, 16), (x - 4, 40, w + 8, 22))
        pygame.draw.rect(self.screen, (60, 20, 20), (x, 44, w, 14))
        fill = int(w * max(0, boss.hp) / boss.max_hp)
        color = (240, 70, 40) if boss.phase == 2 else (220, 130, 40)
        pygame.draw.rect(self.screen, color, (x, 44, fill, 14))
        pygame.draw.line(self.screen, (255, 255, 255), (x + w // 2, 42), (x + w // 2, 60))  # 50% 分界

    def draw_minimap(self):
        g = self.game
        d = g.dmap
        k = 2
        x0, y0 = SCREEN_W - d.width * k - 20, 18
        bg = pygame.Surface((d.width * k + 8, d.height * k + 8), pygame.SRCALPHA)
        bg.fill((0, 0, 0, 140))
        self.screen.blit(bg, (x0 - 4, y0 - 4))
        for y in range(d.height):
            for x in range(d.width):
                t = d.tiles[y][x]
                if t != WALL:
                    color = (200, 70, 70) if t == DOOR else (110, 105, 135)
                    self.screen.fill(color, (x0 + x * k, y0 + y * k, k, k))
        for i, r in enumerate(d.rooms):  # 還沒清空的房間畫紅框、商店畫黃框、事件房依種類上色
            rect = (x0 + r.x * k, y0 + r.y * k, r.w * k, r.h * k)
            if i == g.shop_room:
                pygame.draw.rect(self.screen, YELLOW, rect, 2)
            elif i == g.event_room:
                pygame.draw.rect(self.screen, EVENT_KINDS[g.event_kind][1], rect, 2)
            elif not g.room_cleared[i]:
                pygame.draw.rect(self.screen, (200, 60, 60), rect, 1)
        sx, sy = d.stairs
        self.screen.fill(PURPLE, (x0 + sx * k - 2, y0 + sy * k - 2, k + 4, k + 4))
        px, py = g.player.tile
        self.screen.fill(WHITE, (x0 + px * k - 1, y0 + py * k - 1, k + 2, k + 2))

    def draw_weapons(self):
        p = self.game.player
        x = SCREEN_W - 20
        y = SCREEN_H - 110
        for i in reversed(range(len(p.weapons))):
            w = p.weapons[i]
            sel = i == p.current
            rect = pygame.Rect(0, 0, 150, 70)
            rect.bottomright = (x, y + 70)
            pygame.draw.rect(self.screen, (10, 8, 16), rect.inflate(6, 6))
            pygame.draw.rect(self.screen, PANEL_BG, rect)
            pygame.draw.rect(self.screen, w.color if sel else DARK_GREY, rect, 3)
            icon = self.big(w.image(), 3)
            self.screen.blit(icon, icon.get_rect(center=(rect.centerx, rect.centery - 6)))
            self.text(w.name, self.fs, w.color, (rect.centerx, rect.bottom - 13), center=True)
            if w.curse:
                self.text(CURSES[w.curse][0], self.fs, w.color, (rect.x + 8, rect.y + 4))
            if not w.max_starred and (w.stars or w.copies):   # 升星進度
                progress = f"{w.copies}/{w.copies_needed}"
                self.text(progress, self.fs, YELLOW, (rect.right - 8 - self.fs.size(progress)[0], rect.y + 4))
            x -= 162
        # 技能冷卻
        rect = pygame.Rect(0, 0, 150, 30)
        rect.bottomright = (SCREEN_W - 20, y - 12)
        pygame.draw.rect(self.screen, PANEL_BG, rect)
        if p.skill_timer > 0:
            frac = min(1.0, p.skill_timer / p.skill_cooldown_now)
            pygame.draw.rect(self.screen, DARK_GREY, (rect.x, rect.y, rect.width * frac, rect.height))
        pygame.draw.rect(self.screen, ORANGE if p.skill_timer == 0 else DARK_GREY, rect, 2)
        self.text(f"{p.skill_name}", self.fs, ORANGE if p.skill_timer == 0 else GREY, rect.center, center=True)
        # 暫時效果（遺物觸發的 buff）
        buffs = []
        if p.buff_stacks("bloodlust"):
            buffs.append((f"嗜血×{p.buff_stacks('bloodlust')} {p.buffs['bloodlust'][0]:.1f}s", RED))
        if "sword_qi" in p.buffs:
            buffs.append((f"劍氣 {p.buffs['sword_qi'][0]:.1f}s", PURPLE))
        if p.guaranteed_crits:
            buffs.append(("下一擊必暴擊", YELLOW))
        bx = SCREEN_W - 20
        for label, color in reversed(buffs):
            r = self.text(label, self.fs, color, (bx, rect.y - 28), right=True)
            bx = r.left - 14

    # ---------------- 各狀態畫面 ----------------
    def draw_playing(self):
        pass

    def draw_menu(self):
        t = time.time()
        for i, cls in enumerate(PLAYER_CLASSES):
            img = self.big(class_image(cls, flip=i == 2), 5)
            bob = abs(math.sin(t * 3 + i)) * 8
            self.screen.blit(img, img.get_rect(midbottom=(SCREEN_W // 2 + (i - 1) * 110, 330 - bob)))
        self.text("地牢探索", self.fxl, YELLOW, (SCREEN_W // 2, 110), center=True)
        self.text("Dungeon Crawler", self.fl, GREY, (SCREEN_W // 2, 170), center=True)
        self.menu_list(MAIN_MENU, 390, self.game.menu_index)
        self.text(f"靈魂石 {self.game.profile.souls}", self.fs, (150, 200, 255),
                  (SCREEN_W - 30, 20), right=True)
        self.text("↑↓ 選擇   Enter 確認   F11 全螢幕   M 音樂   - / = 音樂音量   N 音效", self.fs, GREY,
                  (SCREEN_W // 2, SCREEN_H - 40), center=True)

    def draw_class_select(self):
        self.text("選擇職業", self.fxl, YELLOW, (SCREEN_W // 2, 70), center=True)
        card_w, card_h, gap = 340, 440, 30
        left = (SCREEN_W - (card_w * 3 + gap * 2)) // 2
        for i, cls in enumerate(PLAYER_CLASSES):
            rect = pygame.Rect(left + i * (card_w + gap), 140, card_w, card_h)
            sel = i == self.game.menu_index
            pygame.draw.rect(self.screen, (10, 8, 16), rect.inflate(8, 8))
            pygame.draw.rect(self.screen, PANEL_BG, rect)
            pygame.draw.rect(self.screen, YELLOW if sel else DARK_GREY, rect, 3)
            bob = abs(math.sin(time.time() * 6)) * 6 if sel else 0
            img = self.big(class_image(cls), 4)
            self.screen.blit(img, img.get_rect(midbottom=(rect.centerx - 30, rect.y + 130 - bob)))
            wimg = self.big(cls.start_weapon(tier=0).image(), 3)
            self.screen.blit(wimg, wimg.get_rect(midleft=(rect.centerx + 10, rect.y + 95 - bob)))
            self.text(cls.class_name, self.fl, YELLOW if sel else WHITE, (rect.centerx, rect.y + 160), center=True)
            self.text(cls.description, self.fs, WHITE, (rect.centerx, rect.y + 196), center=True)
            stats = f"HP {cls.base_hp}   MP {cls.base_mp}   速度 {cls.speed}"
            self.text(stats, self.fs, GREY, (rect.centerx, rect.y + 226), center=True)
            self.text(f"初始武器：{cls.start_weapon.base_name}", self.fs, GREY, (rect.centerx, rect.y + 254), center=True)
            self.text(f"技能：{cls.skill_name}", self.fm, ORANGE, (rect.centerx, rect.y + 300), center=True)
            self.wrap(cls.skill_desc, self.fs, WHITE, rect.x + 24, rect.y + 330, card_w - 48)
        self.text("←→ 選擇   Enter 確認   Esc 返回", self.fs, GREY, (SCREEN_W // 2, SCREEN_H - 40), center=True)

    def wrap(self, s, font, color, x, y, width):
        line = ""
        for ch in s:
            if font.size(line + ch)[0] > width:
                self.text(line, font, color, (x, y))
                y += font.get_linesize() + 2
                line = ""
            line += ch
        if line:
            self.text(line, font, color, (x, y))

    def draw_name_input(self):
        cls = self.game.pending_class
        img = self.big(class_image(cls), 5)
        self.screen.blit(img, img.get_rect(midbottom=(SCREEN_W // 2, 260)))
        self.text(f"為你的{cls.class_name}取個名字", self.fl, YELLOW, (SCREEN_W // 2, 300), center=True)
        box = pygame.Rect(0, 0, 420, 56)
        box.center = (SCREEN_W // 2, 370)
        pygame.draw.rect(self.screen, (10, 8, 16), box.inflate(8, 8))
        pygame.draw.rect(self.screen, PANEL_BG, box)
        pygame.draw.rect(self.screen, GREY, box, 2)
        caret = "|" if int(time.time() * 2) % 2 else " "
        self.text(self.game.name_text + caret, self.fl, WHITE, box.center, center=True)
        self.text("Enter 開始冒險   Esc 返回（留空則為「無名勇者」）", self.fs, GREY,
                  (SCREEN_W // 2, 430), center=True)

    def draw_talent(self):
        g, p = self.game, self.game.player
        rect = self.box(SCREEN_W - 120, 490)
        title = "選擇一個遺物" if g.talent_mode == "relic" else "選擇一個天賦或遺物"
        self.text(title, self.fl, YELLOW, (SCREEN_W // 2, rect.y + 34), center=True)
        self.text(f"遺物欄 {len(p.relics)}/{MAX_RELICS}　　金幣 {p.gold}", self.fs, GREY,
                  (SCREEN_W // 2, rect.y + 66), center=True)
        n = len(g.talent_choices)
        card_w, gap = 240, 24
        left = (SCREEN_W - (card_w * n + gap * (n - 1))) // 2
        top = rect.y + 92
        for i, t in enumerate(g.talent_choices):
            sel = i == g.menu_index
            card = pygame.Rect(left + i * (card_w + gap), top - (8 if sel else 0), card_w, 280)
            if t.is_relic:
                self.draw_relic_card(card, t, sel)
            else:
                self.draw_talent_card(card, t, sel)
            self.text(f"[{i + 1}]", self.fs, GREY, (card.right - 30, card.y + 10))
        # 重抽 / 跳過按鈕
        by = top + 318
        buttons = [(f"[R] 重抽　{g.reroll_cost} 金幣", YELLOW if p.gold >= g.reroll_cost else GREY),
                   (f"[X] 跳過　+{g.skip_gold} 金幣" if g.skip_gold else "[X] 放棄", WHITE)]
        for j, (label, color) in enumerate(buttons):
            sel = g.menu_index == n + j
            b = pygame.Rect(0, 0, 260, 38)
            b.center = (SCREEN_W // 2 + (j * 2 - 1) * 150, by)
            pygame.draw.rect(self.screen, (55, 48, 78) if sel else (30, 26, 44), b)
            pygame.draw.rect(self.screen, YELLOW if sel else DARK_GREY, b, 2)
            self.text(label, self.fm, color, b.center, center=True)
        self.text("←→ 選擇   Enter 或數字鍵確認   R 重抽   X 跳過", self.fs, GREY,
                  (SCREEN_W // 2, rect.bottom - 22), center=True)

    def card_frame(self, rect, color, sel):
        pygame.draw.rect(self.screen, (10, 8, 16), rect.inflate(6, 6))
        pygame.draw.rect(self.screen, (40, 34, 58) if sel else (30, 26, 44), rect)
        pygame.draw.rect(self.screen, color if sel else DARK_GREY, rect, 3)

    def draw_talent_card(self, rect, t, sel):
        self.card_frame(rect, t.color, sel)
        self.text("天賦", self.fs, GREY, (rect.x + 14, rect.y + 10))
        icon = self.big(sprites.get("talent", tint=t.color), 6)
        self.screen.blit(icon, icon.get_rect(center=(rect.centerx, rect.y + 62)))
        self.text(t.name, self.fl, t.color, (rect.centerx, rect.y + 125), center=True)
        self.wrap(t.desc, self.fs, WHITE, rect.x + 20, rect.y + 160, rect.width - 40)
        have = self.game.player.talents.count(t.__name__)
        if have:
            self.text(f"已擁有 {have}", self.fs, GREY, (rect.centerx, rect.bottom - 22), center=True)

    def draw_relic_card(self, rect, r, sel):
        """遺物卡：流派顏色的雙框、觸發條件、會不會觸發共鳴。"""
        self.card_frame(rect, r.color, sel)
        pygame.draw.rect(self.screen, r.color, rect.inflate(-10, -10), 1)
        self.text(f"遺物 · {r.tag_name()}", self.fs, r.color, (rect.x + 14, rect.y + 10))
        icon = self.big(sprites.get("talent", tint=r.color), 6)
        self.screen.blit(icon, icon.get_rect(center=(rect.centerx, rect.y + 62)))
        self.text(r.name, self.fl, r.color, (rect.centerx, rect.y + 118), center=True)
        self.text(f"觸發：{r.trigger}", self.fs, ORANGE, (rect.centerx, rect.y + 150), center=True)
        self.wrap(r.desc, self.fs, WHITE, rect.x + 20, rect.y + 176, rect.width - 40)
        p = self.game.player
        have = p.tag_count(r.tag)
        if have + 1 >= RESONANCE and not p.has_resonance(r.tag):
            self.text("★ 拿了就共鳴！", self.fs, r.color, (rect.centerx, rect.bottom - 24), center=True)
        elif have:
            self.text(f"已有同流派 {have} 個", self.fs, GREY, (rect.centerx, rect.bottom - 24), center=True)

    def draw_relic_replace(self):
        g, p = self.game, self.game.player
        new = g.pending_relic
        rect = self.box(760, 470)
        self.text(f"遺物欄已滿（{MAX_RELICS}/{MAX_RELICS}）", self.fl, YELLOW, (rect.centerx, rect.y + 36), center=True)
        self.text(f"新遺物：{new.name}（{new.tag_name()}）— {new.trigger}，{new.desc}", self.fs, new.color,
                  (rect.centerx, rect.y + 76), center=True)
        self.text("選一個要丟掉的遺物：", self.fm, WHITE, (rect.x + 40, rect.y + 108))
        for i in range(len(p.relics) + 1):
            y = rect.y + 146 + i * 48
            sel = i == g.menu_index
            row = pygame.Rect(rect.x + 30, y, rect.width - 60, 40)
            if sel:
                pygame.draw.rect(self.screen, (55, 48, 78), row)
            if i < len(p.relics):
                r = RELICS_BY_NAME[p.relics[i]]
                self.text(f"[{i + 1}] {r.name}", self.fm, r.color, (row.x + 14, row.y + 8))
                self.text(f"{r.tag_name()}｜{r.trigger}：{r.desc}", self.fs, WHITE if sel else GREY,
                          (row.x + 190, row.y + 11))
            else:
                self.text("放棄新遺物（回到選擇畫面）", self.fm, YELLOW if sel else WHITE, (row.x + 14, row.y + 8))
        self.text("↑↓ 選擇   Enter 或數字鍵確認   Esc 返回", self.fs, GREY, (rect.centerx, rect.bottom - 22),
                  center=True)

    def draw_upgrades(self):
        prof = self.game.profile
        self.text("局外強化", self.fxl, YELLOW, (SCREEN_W // 2, 70), center=True)
        self.text(f"靈魂石：{prof.souls}", self.fl, (150, 200, 255), (SCREEN_W // 2, 130), center=True)
        for i, (key, name, desc, max_lv, _) in enumerate(UPGRADES):
            y = 190 + i * 70
            sel = i == self.game.menu_index
            row = pygame.Rect(SCREEN_W // 2 - 400, y, 800, 58)
            pygame.draw.rect(self.screen, (50, 44, 72) if sel else PANEL_BG, row)
            pygame.draw.rect(self.screen, YELLOW if sel else DARK_GREY, row, 2)
            lv = prof.levels[key]
            self.text(name, self.fl, YELLOW if sel else WHITE, (row.x + 20, row.y + 12))
            self.text(f"{desc}　（每級）", self.fs, GREY, (row.x + 190, row.y + 19))
            pips = "".join("■" if j < lv else "□" for j in range(max_lv))
            self.text(pips, self.fm, (150, 200, 255), (row.right - 250, row.y + 16))
            cost = "MAX" if lv >= max_lv else f"{prof.cost(key)} 靈魂石"
            self.text(cost, self.fm, WHITE, (row.right - 20, row.y + 16), right=True)
        sel = self.game.menu_index == len(UPGRADES)
        self.text("> 返回 <" if sel else "返回", self.fl, YELLOW if sel else WHITE,
                  (SCREEN_W // 2, 190 + len(UPGRADES) * 70 + 30), center=True)
        self.text("每局結束時依分數獲得靈魂石（分數 ÷ 40）   ↑↓ 選擇   Enter 購買   Esc 返回",
                  self.fs, GREY, (SCREEN_W // 2, SCREEN_H - 40), center=True)

    def draw_pause(self):
        g = self.game
        rect = self.box(380, 446)
        self.text("暫停", self.fl, YELLOW, (rect.centerx, rect.y + 40), center=True)
        labels = {"全螢幕": "全螢幕：" + ("開" if g.profile.fullscreen else "關"),
                  "音樂": "音樂：" + (g.music.label() if g.music else "無音效裝置"),
                  "音效": "音效：" + ("關" if g.profile.sfx_muted else "開")}
        options = [labels.get(o, o) for o in PAUSE_MENU]
        self.menu_list(options, rect.y + 100, g.menu_index, cx=rect.centerx)
        self.text("M 音樂開關   - / = 音樂音量   N 音效開關", self.fs, GREY, (rect.centerx, rect.bottom - 22),
                  center=True)

    def draw_slots(self):
        g = self.game
        rect = self.box(640, 340, shade=g.slot_return != "menu")
        title = "選擇存檔槽位" if g.slot_mode == "save" else "選擇要讀取的存檔"
        self.text(title, self.fl, YELLOW, (rect.centerx, rect.y + 36), center=True)
        for i in range(NUM_SAVE_SLOTS + 1):
            y = rect.y + 90 + i * 52
            sel = i == g.menu_index
            if i == NUM_SAVE_SLOTS:
                label = "返回"
            else:
                summary = save_system.slot_summary(i + 1)
                label = f"槽位 {i + 1}：{summary or '（空）'}"
            row = pygame.Rect(rect.x + 24, y - 6, rect.width - 48, 40)
            if sel:
                pygame.draw.rect(self.screen, (55, 48, 78), row)
            self.text(label, self.fm, YELLOW if sel else WHITE, (row.x + 14, row.y + 8))

    def draw_game_over(self):
        g = self.game
        e = g.final_entry
        rect = self.box(500, 370)
        self.text("你倒下了", self.fxl, RED, (rect.centerx, rect.y + 60), center=True)
        lines = [
            f"{e['name']}（{e['class']}）Lv{e['level']}",
            f"抵達地下 {e['depth']} 層，擊殺 {e['kills']} 隻怪物",
            f"擊敗你的是：{e['killed_by']}",
            f"最終分數：{e['score']}",
            f"排行榜第 {g.final_rank} 名！" if g.final_rank else "未能進入排行榜",
            f"獲得靈魂石 {g.souls_earned}（主選單「局外強化」使用）",
        ]
        for i, line in enumerate(lines):
            color = (150, 200, 255) if i == 5 else YELLOW if i >= 3 else WHITE
            self.text(line, self.fm, color, (rect.centerx, rect.y + 130 + i * 32), center=True)
        self.text("按 Enter 查看排行榜", self.fs, GREY, (rect.centerx, rect.bottom - 22), center=True)

    def draw_leaderboard(self):
        self.text("排行榜", self.fxl, YELLOW, (SCREEN_W // 2, 70), center=True)
        scores = leaderboard.load_scores()
        cols = [("名次", 150), ("名字", 230), ("職業", 440), ("分數", 550), ("層數", 670),
                ("等級", 770), ("擊殺", 870), ("日期", 980)]
        y = 150
        for label, x in cols:
            self.text(label, self.fm, GREY, (x, y))
        pygame.draw.line(self.screen, DARK_GREY, (140, y + 32), (SCREEN_W - 140, y + 32), 2)
        if not scores:
            self.text("還沒有紀錄，快去冒險吧！", self.fm, WHITE, (SCREEN_W // 2, 260), center=True)
        for i, s in enumerate(scores):
            y = 196 + i * 40
            color = YELLOW if self.game.final_rank == i + 1 else WHITE
            vals = [i + 1, s["name"], s["class"], s["score"], s["depth"], s["level"], s["kills"], s["date"]]
            for (_, x), v in zip(cols, vals):
                self.text(v, self.fm, color, (x, y))
        self.text("Enter / Esc 回主選單", self.fs, GREY, (SCREEN_W // 2, SCREEN_H - 40), center=True)
