"""自動化測試（不開視窗）：python tests/smoke_test.py [截圖輸出資料夾]

檢查：地圖連通性、BFS/A* 正確性、AI 機器人自動遊玩不當機、存讀檔一致、排行榜、選單流程，
以及遺物觸發系統、重抽 / 跳過、房間變異規則、惡魔祭壇、賭博商人、第二隻 Boss。
"""
import math
import os
import random
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

import leaderboard  # noqa: E402
import save_system  # noqa: E402
from config import MAP_W, MAP_H, SCREEN_W, SCREEN_H, TILE  # noqa: E402
from dungeon import generate_dungeon  # noqa: E402
from game import Game, Controls  # noqa: E402
from pathfinding import bfs, astar  # noqa: E402
from player import PLAYER_CLASSES  # noqa: E402
from spawner import tile_center  # noqa: E402
from weapons import MeleeWeapon  # noqa: E402

import config  # noqa: E402
from boss import DemonLord  # noqa: E402
from items import ShopItem, Gold  # noqa: E402
from meta import Profile  # noqa: E402
from talents import ALL_TALENTS, grant  # noqa: E402
from boss import Necromancer  # noqa: E402
from events import DemonDeal, GambleBox  # noqa: E402
from monsters import Mimic, Goblin, SkeletonArcher  # noqa: E402
from relics import ALL_RELICS, RELICS_BY_NAME  # noqa: E402
from weapons import Sword, Bow  # noqa: E402

TMP = Path(tempfile.mkdtemp())
save_system.SAVE_DIR = TMP / "saves"
leaderboard.LEADERBOARD_FILE = TMP / "leaderboard.json"
config.PROFILE_FILE = TMP / "profile.json"
DT = 1 / 60


def test_map_generation():
    for seed in range(100):
        m = generate_dungeon(MAP_W, MAP_H, seed)
        assert m.all_connected(m.rooms[0].center), f"seed {seed}: 地圖不連通"
        assert m.is_walkable(*m.stairs)
        assert generate_dungeon(MAP_W, MAP_H, seed).tiles == m.tiles, "同 seed 應產生同地圖"
        for i, doors in enumerate(m.doors):
            assert doors, f"seed {seed}: 房間 {i} 沒有出入口"
    print(f"[OK] 100 張地圖全部連通、每個房間都有門、seed 可重現（平均 {len(m.rooms)} 個房間）")


def test_pathfinding():
    rng = random.Random(1)
    total_b = total_a = 0
    for seed in range(50):
        m = generate_dungeon(MAP_W, MAP_H, seed)
        floors = [(x, y) for y in range(MAP_H) for x in range(MAP_W) if m.is_walkable(x, y)]
        for _ in range(10):
            a, b = rng.sample(floors, 2)
            pb, eb = bfs(a, b, m.is_walkable)
            pa, ea = astar(a, b, m.is_walkable)
            assert pb and pa and len(pb) == len(pa), "BFS 與 A* 最短路徑長度應相同"
            assert pa[-1] == b and all(m.is_walkable(*p) for p in pa)
            total_b += eb
            total_a += ea
    print(f"[OK] BFS / A* 路徑長度一致；平均展開 BFS {total_b / 500:.0f} 格，A* {total_a / 500:.0f} 格")


class Bot:
    """簡單的自動玩家：有怪就打，沒怪就去下一個未清空的房間或傳送門。"""

    def __init__(self, game, rng):
        self.g, self.rng = game, rng
        self.path, self.goal, self.timer = [], None, 0

    def controls(self):
        g, p = self.g, self.g.player
        active = [m for m in g.monsters if m.active]
        aim, fire = None, False
        if active:
            target = min(active, key=p.distance_to)
            aim, fire = (target.x, target.y - 6), True
            want = 14 if isinstance(p.weapon, MeleeWeapon) else 55
            goal = target.tile if p.distance_to(target) > want else None
            if self.rng.random() < 0.01:
                p.use_skill(g)
        else:
            todo = [i for i, c in enumerate(g.room_cleared) if not c]
            if todo:
                room = min((g.dmap.rooms[i] for i in todo),
                           key=lambda r: abs(r.center[0] - p.tile[0]) + abs(r.center[1] - p.tile[1]))
                goal = room.center
            else:
                goal = g.dmap.stairs
                if g.at_portal():
                    g.interact()
                    return Controls()
            if g.nearby_interactable() and self.rng.random() < 0.02:
                g.interact()
        if goal is None:
            a = self.rng.uniform(0, math.tau)
            return Controls((math.cos(a), math.sin(a)), aim, fire)
        self.timer -= 1
        if goal != self.goal or self.timer <= 0 or not self.path:
            self.goal, self.timer = goal, 15
            self.path, _ = astar(p.tile, goal, g.dmap.is_walkable)
        while self.path and math.dist(tile_center(self.path[0]), p.pos) < 3:
            self.path.pop(0)
        if not self.path:
            return Controls((0.0, 0.0), aim, fire)
        tx, ty = tile_center(self.path[0])
        a = math.atan2(ty - p.y, tx - p.x)
        return Controls((math.cos(a), math.sin(a)), aim or (tx, ty), fire)


def run_bot(game, seconds, rng):
    bot = Bot(game, rng)
    for _ in range(int(seconds / DT)):
        if game.state == "talent":
            game.choose_talent(rng.randrange(len(game.talent_choices)))
        if game.state == "relic_replace":
            game.replace_relic(rng.randrange(len(game.player.relics)))
        if game.state != "playing":
            break
        game.update(DT, bot.controls())


def test_boss():
    random.seed(5)
    game = Game()
    game.start_new_game(PLAYER_CLASSES[0], "測試")
    game.depth = 5
    game.new_floor()
    boss = next(m for m in game.monsters if isinstance(m, DemonLord))
    arena = game.dmap.rooms[1]
    game.player.x, game.player.y = tile_center((arena.x + 3, arena.center[1]))
    game.player.max_hp = game.player.hp = 99999
    run_bot(game, 1, random.Random(1))
    assert game.active_room == 1 and boss.active, "進入競技場後 Boss 要啟動"
    seen = set()
    for _ in range(int(40 / DT)):
        game.update(DT, Bot(game, random.Random(2)).controls())
        seen.add(boss.state)
        if boss.hp < boss.max_hp * 0.6:
            boss.hp = max(boss.hp, boss.max_hp * 0.45)
        if game.state != "playing":
            break
    assert boss.phase == 2, "Boss 血量低於一半要進入第二階段"
    boss.hp = 0
    game.update(DT, Controls())
    game.update(DT, Controls())
    assert game.portal_open() and not game.monsters, "Boss 死亡後傳送門開啟、手下消失"
    game.player.x, game.player.y = tile_center(game.dmap.stairs)
    game.interact()
    assert game.state == "talent" and len(game.talent_choices) == 3
    assert sum(c.is_relic for c in game.talent_choices) == 1, "選項裡要有 1 個遺物"
    game.choose_talent(0)
    assert game.depth == 6 and game.state == "playing"
    assert len(game.player.talents) + len(game.player.relics) == 1
    print(f"[OK] Boss 層：啟動、使用招式 {sorted(seen)}、進入第二階段、擊敗後選天賦下樓")


def test_shop_and_talents():
    random.seed(9)
    game = Game()
    game.start_new_game(PLAYER_CLASSES[1], "測試")
    game.depth = 2
    game.new_floor()
    assert game.shop_room is not None
    shop = [it for it in game.items if isinstance(it, ShopItem)]
    assert len(shop) == 4
    p = game.player
    p.gold, p.hp, p.mp = 9999, 1, 0
    for it in shop:
        p.x, p.y = it.x, it.y
        game.interact()
        if game.state == "talent":
            game.choose_talent(0)
    assert not any(isinstance(it, ShopItem) for it in game.items), "四樣商品都應該買得到"
    assert len(p.weapons) == 2 and p.talents
    for t in ALL_TALENTS:  # 全部天賦都拿到上限，確認不會出錯
        while t.available(p):
            grant(p, t, game)
    before = game.to_dict()
    g2 = Game()
    g2.load_from_dict(before)
    assert g2.to_dict() == before, "天賦數值要能存讀檔"
    print(f"[OK] 商店四樣商品可購買；{len(ALL_TALENTS)} 種天賦疊滿後可正常存讀檔")


def test_meta_progression():
    prof = Profile()
    prof.add_souls(200)
    ok, _ = prof.buy("hp")
    assert ok and prof.levels["hp"] == 1 and prof.souls == 185
    game = Game()
    game.start_new_game(PLAYER_CLASSES[0], "測試")
    assert game.player.max_hp == PLAYER_CLASSES[0].base_hp + 4, "局外強化要套用到新的一局"
    game.player.hp = 0
    game.on_player_death()
    assert game.souls_earned >= 0 and Profile().souls == prof.souls + game.souls_earned
    print("[OK] 局外成長：購買強化、套用到新局、死亡獲得靈魂石")


def test_gameplay_and_save():
    rng = random.Random(7)
    results = []
    for run in range(6):
        random.seed(run)
        game = Game()
        game.start_new_game(PLAYER_CLASSES[run % 3], f"機器人{run}")
        run_bot(game, 120, rng)
        cleared = sum(game.room_cleared)
        results.append((game.player.class_name, game.depth, cleared, game.state == "game_over"))
        if game.state == "game_over":
            continue
        before = game.to_dict()
        save_system.save_game(game, 1)
        g2 = Game()
        g2.load_from_dict(save_system.load_game(1))
        g2.state = "playing"
        assert g2.to_dict() == before, "存檔後讀檔狀態應完全相同"
        run_bot(g2, 10, rng)  # 讀檔後還能繼續玩
    deaths = sum(r[3] for r in results)
    print(f"[OK] 機器人各玩 120 秒無錯誤：最深第 {max(r[1] for r in results)} 層、死亡 {deaths}/6 場")
    for cls, depth, cleared, dead in results:
        print(f"      {cls}：到達第 {depth} 層，本層清空 {cleared} 間房{'（陣亡）' if dead else ''}")


def test_room_lock():
    random.seed(3)
    game = Game()
    game.start_new_game(PLAYER_CLASSES[0], "測試")
    idx = next(i for i, c in enumerate(game.room_cleared) if not c)
    room = game.dmap.rooms[idx]
    game.player.x, game.player.y = tile_center(room.center)
    game.update(DT, Controls())
    assert game.active_room == idx
    assert all(game.dmap.tile(*c) == "+" for c in game.dmap.doors[idx]), "進房後門要關上"
    assert all(m.active for m in game.monsters if m.room_id == idx)
    for m in [m for m in game.monsters if m.room_id == idx]:
        m.hp = 0
    for _ in range(5):  # 史萊姆會分裂，多處理幾次
        game.update(DT, Controls())
        for m in [m for m in game.monsters if m.room_id == idx]:
            m.hp = 0
    game.update(DT, Controls())
    assert game.room_cleared[idx] and game.active_room is None
    assert all(game.dmap.is_walkable(*c) for c in game.dmap.doors[idx]), "清空後門要打開"
    print("[OK] 進房鎖門、清空開門、掉落獎勵正常")


def test_leaderboard():
    for s in [50, 300, 120]:
        leaderboard.add_score({"name": "x", "class": "戰士", "score": s, "depth": 1,
                               "level": 1, "kills": 0, "date": "2026-01-01"})
    scores = [e["score"] for e in leaderboard.load_scores()]
    assert scores == sorted(scores, reverse=True)
    print(f"[OK] 排行榜依分數排序：{scores[:5]}")


def test_ui_flow():
    def key(k):
        return pygame.event.Event(pygame.KEYDOWN, key=k, mod=0, unicode="")

    game = Game()
    game.handle_event(key(pygame.K_RETURN))
    assert game.state == "class_select"
    game.handle_event(key(pygame.K_RIGHT))
    game.handle_event(key(pygame.K_RETURN))
    assert game.state == "name_input"
    game.handle_event(pygame.event.Event(pygame.TEXTINPUT, text="阿明"))
    game.handle_event(key(pygame.K_RETURN))
    assert game.state == "playing" and game.player.name == "阿明" and game.player.class_name == "法師"
    for k in (pygame.K_SPACE, pygame.K_q, pygame.K_e):
        game.handle_event(key(k))
    game.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=3, pos=(0, 0)))
    for _ in range(30):
        game.update(DT, Controls((1.0, 0.0), (game.player.x + 50, game.player.y), True))
    pos = game.player.pos
    game.handle_event(key(pygame.K_F5))
    game.handle_event(key(pygame.K_RETURN))
    assert game.state == "playing" and save_system.slot_summary(1)
    for _ in range(30):
        game.update(DT, Controls((0.0, 1.0)))
    game.handle_event(key(pygame.K_ESCAPE))
    game.handle_event(key(pygame.K_DOWN))
    game.handle_event(key(pygame.K_DOWN))
    game.handle_event(key(pygame.K_RETURN))
    assert game.state == "slots" and game.slot_mode == "load"
    game.handle_event(key(pygame.K_RETURN))
    assert game.state == "playing" and math.dist(game.player.pos, pos) < 0.1
    print("[OK] 選單 / 輸入名字 / 技能 / 存檔 / 讀檔流程正常")


def screenshots(out_dir):
    from renderer import Renderer
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    pygame.init()
    screen = pygame.display.set_mode((SCREEN_W, SCREEN_H))
    game = Game()
    r = Renderer(game, screen)

    def shot(name):
        r.draw()
        pygame.image.save(screen, str(out / f"{name}.png"))

    shot("1_menu")
    game.go("class_select")
    shot("2_class_select")
    random.seed(11)
    game.start_new_game(PLAYER_CLASSES[2], "小明")
    idx = next(i for i, c in enumerate(game.room_cleared) if not c and
               sum(m.room_id == i for m in game.monsters) >= 3)
    room = game.dmap.rooms[idx]
    game.player.x, game.player.y = tile_center((room.x + 1, room.center[1]))
    game.player.weapons.append(__import__("weapons").Bow(tier=2))
    game.snap_camera()
    game.update(DT, Controls())
    game.player.x, game.player.y = tile_center((room.x + 2, room.center[1]))
    bot = Bot(game, random.Random(1))
    for _ in range(50):
        game.update(DT, bot.controls())
    game.shake_amt = 0
    shot("3_combat")
    game.offer_talents(after="resume")
    shot("4_talent")
    game.choose_talent(0)

    game.depth = 5
    game.new_floor()
    arena = game.dmap.rooms[1]
    game.player.x, game.player.y = tile_center((arena.x + 4, arena.center[1] + 2))
    game.player.max_hp = game.player.hp = 9999
    game.snap_camera()
    bot = Bot(game, random.Random(4))
    boss = game.monsters[0]
    for _ in range(int(6 / DT)):
        game.update(DT, bot.controls())
    boss.hp = int(boss.max_hp * 0.4)
    for _ in range(int(3 / DT)):
        game.update(DT, bot.controls())
    game.shake_amt = 0
    shot("5_boss")

    game.depth = 2
    game.new_floor()
    shop_room = game.dmap.rooms[game.shop_room]
    game.player.x, game.player.y = tile_center((shop_room.center[0] - 1, shop_room.center[1] + 2))
    game.player.gold = 120
    game.snap_camera()
    game.update(DT, Controls())
    shot("6_shop")

    # ---- 新功能 ----
    p = game.player
    p.relics = []
    for rel in ALL_RELICS[:3] + ALL_RELICS[8:10]:
        p.add_relic(rel, game)
    p.buffs["bloodlust"] = [2.4, 2]
    p.gold = 300
    game.offer_talents(after="resume")
    game.menu_index = 1
    shot("9_talent_relic")
    game.choose_talent(next(i for i, c in enumerate(game.talent_choices) if c.is_relic))
    shot("10_relic_replace")
    game.pending_relic = None
    game.go("playing")

    for rule in ("dark", "swamp", "mirror", "timed"):
        g2, idx = find_floor_with(rule, 2)
        g2.player.max_hp = g2.player.hp = 9999
        r.game = g2
        room = g2.dmap.rooms[idx]
        g2.player.x, g2.player.y = tile_center(room.center)
        g2.snap_camera()
        g2.update(DT, Controls())
        bot = Bot(g2, random.Random(3))
        for _ in range(int((2.6 if rule != "timed" else 4) / DT)):
            g2.update(DT, bot.controls())
        g2.shake_amt = 0
        shot(f"11_room_{rule}")

    for kind in ("demon", "gamble"):
        g2 = find_event(kind)
        r.game = g2
        room = g2.dmap.rooms[g2.event_room]
        g2.player.x, g2.player.y = tile_center((room.center[0], room.center[1] + 2))
        g2.player.gold = 200
        g2.snap_camera()
        g2.update(DT, Controls())
        shot(f"12_event_{kind}")
    box = next(it for it in g2.items if isinstance(it, GambleBox))
    box.win_mimic(g2.player, g2, 0, 0)
    for _ in range(20):
        g2.update(DT, Controls())
    shot("13_mimic")

    g2 = fresh_game(1, depth=10, seed=6)
    r.game = g2
    arena = g2.dmap.rooms[1]
    g2.player.x, g2.player.y = tile_center((arena.x + 4, arena.center[1] + 2))
    g2.player.max_hp = g2.player.hp = 9999
    g2.snap_camera()
    bot = Bot(g2, random.Random(4))
    boss = g2.monsters[0]
    for i in range(int(9 / DT)):
        g2.update(DT, bot.controls())
        if i == int(4 / DT):
            boss.hp = int(boss.max_hp * 0.4)
            boss.raise_dead(g2, 4)
    boss.start_pattern("spikes", g2)
    for _ in range(int(0.6 / DT)):
        g2.update(DT, bot.controls())
    g2.shake_amt = 0
    shot("14_necromancer")
    r.game = game

    game.player.hp = 0
    game.death_cause = "獸人"
    game.on_player_death()
    shot("7_game_over")
    game.go("upgrades")
    shot("8_upgrades")
    print(f"[OK] 截圖已輸出到 {out}")


def fresh_game(cls_index=0, depth=1, seed=1):
    random.seed(seed)
    game = Game()
    game.start_new_game(PLAYER_CLASSES[cls_index], "測試")
    if depth != 1:
        game.depth = depth
        game.new_floor()
    return game


def enter_room(game, idx):
    game.player.x, game.player.y = tile_center(game.dmap.rooms[idx].center)
    game.update(DT, Controls())
    assert game.active_room == idx


def test_relic_hooks():
    """5 個勾點都會被觸發，而且遺物自己的傷害不會再觸發 on_hit（不會無限連鎖）。"""
    game = fresh_game(0, seed=2)
    p = game.player
    calls = []

    class Spy(ALL_RELICS[0].__base__):
        tag = "kill"
        name = "測試"

        @classmethod
        def on_kill(cls, p, g, m): calls.append("on_kill")

        @classmethod
        def on_hit(cls, p, g, t, d, c):
            calls.append("on_hit")
            p.deal_damage(t, 1, g, proc=False)   # 遺物傷害：不能再觸發

        @classmethod
        def on_crit(cls, p, g, t, d): calls.append("on_crit")

        @classmethod
        def on_skill(cls, p, g): calls.append("on_skill")

        @classmethod
        def on_room_clear(cls, p, g, i): calls.append("on_room_clear")

    RELICS_BY_NAME["Spy"] = Spy
    p.relics = ["Spy"]
    idx = next(i for i, c in enumerate(game.room_cleared) if not c)
    enter_room(game, idx)
    m = next(m for m in game.monsters if m.room_id == idx)
    p.guaranteed_crits = 1
    p.deal_damage(m, 1, game)
    assert calls.count("on_hit") == 1 and "on_crit" in calls
    p.use_skill(game)
    assert "on_skill" in calls
    for mm in [mm for mm in game.monsters if mm.room_id == idx]:
        mm.hp = 0
    for _ in range(6):
        game.update(DT, Controls())
        for mm in [mm for mm in game.monsters if mm.room_id == idx]:
            mm.hp = 0
    assert "on_kill" in calls and "on_room_clear" in calls
    del RELICS_BY_NAME["Spy"]
    p.relics = []

    # 每個真的遺物都實際觸發一次，確認不會出錯
    p.relics = [r.__name__ for r in ALL_RELICS[:5]]
    idx = next(i for i, c in enumerate(game.room_cleared) if not c)
    enter_room(game, idx)
    for r in ALL_RELICS:
        p.relics = [r.__name__]
        targets = [m for m in game.monsters if m.room_id == idx and m.is_alive]
        if targets:
            p.guaranteed_crits = 1
            p.deal_damage(targets[0], 1, game)
            r.on_kill(p, game, targets[-1])
        p.skill_timer = 0
        p.use_skill(game)
        r.on_room_clear(p, game, idx)
        for _ in range(80):
            game.update(DT, Controls())
    assert p.buffs or p.relic_state, "遺物狀態要有紀錄"
    print(f"[OK] 觸發系統：5 個勾點都會觸發、遺物傷害不會連鎖觸發；{len(ALL_RELICS)} 個遺物都能正常運作")


def test_relic_slots_and_resonance():
    game = fresh_game(0, seed=3)
    p = game.player
    gold = [r for r in ALL_RELICS if r.tag == "gold"]
    for r in gold:
        p.add_relic(r, game)
    assert p.has_resonance("gold") and p.gold_gain_mult() > 1.2, "同流派 2 個要共鳴"
    others = [r for r in ALL_RELICS if r.tag != "gold"]
    for r in others[:3]:
        assert p.add_relic(r, game)
    assert len(p.relics) == 5 and not p.add_relic(others[3], game), "最多 5 個"
    game.talent_choices = [others[3]]
    game.talent_after = "resume"
    game.choose_talent(0)
    assert game.state == "relic_replace" and game.pending_relic is others[3]
    game.replace_relic(0)
    assert others[3].__name__ in p.relics and gold[0].__name__ not in p.relics and len(p.relics) == 5
    assert not p.has_resonance("gold") and game.state == "playing"
    print("[OK] 遺物欄上限 5 個、滿了要選一個丟掉、同流派 2 個觸發共鳴")


def test_reroll_and_skip():
    game = fresh_game(1, seed=4)
    p = game.player
    p.gold = 500
    game.offer_talents(after="resume")
    cost1 = game.reroll_cost
    assert game.reroll_talents() and p.gold == 500 - cost1
    assert game.reroll_cost > cost1, "每次重抽要漲價"
    p.gold = 0
    assert not game.reroll_talents(), "金幣不夠不能重抽"
    game.skip_talents()
    assert game.state == "playing" and p.gold == game.skip_gold and not p.talents and not p.relics
    # 用 HP 換的遺物選擇不能跳過換金幣
    game.offer_talents(after="resume", mode="relic")
    assert all(c.is_relic for c in game.talent_choices) and game.skip_gold == 0
    game.skip_talents()
    # 下樓時的選擇跳過後也要下樓
    depth = game.depth
    game.offer_talents(after="descend")
    game.skip_talents()
    assert game.depth == depth + 1
    # 拿劍的戰士不會抽到「多重射擊」「穿透」
    w = fresh_game(0, seed=5)
    from talents import roll_talents, MultiShot, Piercing
    for _ in range(50):
        picks = roll_talents(w.player, 4)
        assert MultiShot not in picks and Piercing not in picks
    print(f"[OK] 重抽（{cost1} 金幣起、每次漲價）、跳過（+金幣）、近戰不會抽到無效的遠程天賦")


def find_floor_with(rule, cls_index=0):
    for seed in range(1, 200):
        game = fresh_game(cls_index, depth=3, seed=seed)
        if rule in game.room_variants:
            return game, game.room_variants.index(rule)
    raise AssertionError(f"找不到有 {rule} 的樓層")


def test_room_variants():
    # 第 1、2 層沒有變異房
    for seed in range(10):
        assert not any(fresh_game(0, depth=2, seed=seed).room_variants)
    # 沼澤：玩家與近戰怪變慢、弓手不變
    game, idx = find_floor_with("swamp")
    enter_room(game, idx)
    p = game.player
    assert game.terrain_mult(p) < 1 and game.terrain_mult(Goblin(0, 0)) < 1
    assert game.terrain_mult(SkeletonArcher(0, 0)) == 1
    x0 = p.x
    for m in game.monsters:
        m.active = False
    for _ in range(30):
        game.update(DT, Controls((1.0, 0.0)))
    slow = p.x - x0
    assert 0 < slow < p.speed * 0.5 * 0.7, "沼澤裡要變慢"
    # 鏡像：按右下往左上走
    game, idx = find_floor_with("mirror")
    enter_room(game, idx)
    for m in game.monsters:
        m.active = False
    x0, y0 = game.player.pos
    for _ in range(20):
        game.update(DT, Controls((0.7071, 0.7071)))
    assert game.player.x < x0 and game.player.y < y0, "鏡像房按右下要往左上"
    # 限時：時間到就算過關
    game, idx = find_floor_with("timed")
    game.player.max_hp = game.player.hp = 99999
    enter_room(game, idx)
    assert game.room_timer > 0
    for _ in range(int(21 / DT)):
        game.update(DT, Controls())
        if game.room_cleared[idx]:
            break
    assert game.room_cleared[idx] and not any(m.room_id == idx for m in game.monsters)
    # 黑暗：只是畫面效果，確認規則有套上
    game, idx = find_floor_with("dark")
    enter_room(game, idx)
    assert game.current_rule() == "dark"
    counts = {}
    for seed in range(1, 40):
        for v in fresh_game(0, depth=4, seed=seed).room_variants:
            counts[v] = counts.get(v, 0) + 1
    print(f"[OK] 變異房：沼澤變慢（遠程怪不受影響）、鏡像上下左右反轉、限時房撐過就過關、黑暗房；分布 {counts}")


def find_event(kind):
    for seed in range(1, 100):
        game = fresh_game(0, depth=4, seed=seed)
        if game.event_kind == kind:
            return game
    raise AssertionError(kind)


def test_demon_deal():
    game = find_event("demon")
    p = game.player
    deals = {it.kind: it for it in game.items if isinstance(it, DemonDeal)}
    assert set(deals) == {"relic", "power", "curse"}
    hp0, dmg0 = p.max_hp, p.damage_mult
    p.x, p.y = deals["power"].x, deals["power"].y
    game.interact()
    assert p.max_hp == hp0 - 5 and abs(p.damage_mult - dmg0 - 0.3) < 1e-9
    assert deals["power"] not in game.items, "契約只能簽一次"
    p.x, p.y = deals["relic"].x, deals["relic"].y
    game.interact()
    assert game.state == "talent" and all(c.is_relic for c in game.talent_choices)
    game.choose_talent(0)
    assert len(p.relics) == 1 and p.max_hp == hp0 - 11
    p.x, p.y = deals["curse"].x, deals["curse"].y
    game.interact()
    cursed = next(w for w in p.weapons if w.curse)
    assert cursed.tier == 3 and cursed.power > Sword(tier=3).power
    # 詛咒武器丟不掉：手上兩把（一把詛咒），撿新武器只能換掉另一把
    p.current = p.weapons.index(cursed)
    bow = Bow(p.x, p.y, tier=0)
    game.items.append(bow)
    game.interact()
    assert cursed in p.weapons and bow in p.weapons
    # 生命上限不夠就不能簽
    deal = DemonDeal(p.x, p.y, kind="power")
    p.max_hp = 12
    assert not deal.buy(p, game)
    # 詛咒效果
    p.max_hp = p.hp = 30
    cursed.curse = "fragile"
    before = p.hp
    p.invuln = 0
    p.take_damage(2, game)
    assert before - p.hp == 3 - p.defense
    print("[OK] 惡魔祭壇：三種契約扣最大 HP、只能簽一次、詛咒武器更強但丟不掉並有副作用")


def test_gambler():
    game = find_event("gamble")
    p = game.player
    boxes = [it for it in game.items if isinstance(it, GambleBox)]
    assert len(boxes) == 3 and boxes[0].price < boxes[1].price < boxes[2].price
    p.gold = 100000
    outcomes = {}
    rng = random.Random(1)
    for box in boxes:
        for _ in range(3):
            n_items, n_mon, gold = len(game.items), len(game.monsters), p.gold
            price = box.price
            assert box.buy(p, game, rng)
            if game.state == "talent":
                kind = "relic" if game.talent_mode == "relic" else "talent"
                game.choose_talent(0)
            elif len(game.monsters) > n_mon:
                kind = "mimic"
            elif p.gold > gold - price:
                kind = "gold"
            elif len(game.items) > n_items:
                kind = "item"
            else:
                kind = "nothing"
            outcomes[kind] = outcomes.get(kind, 0) + 1
            if game.state == "relic_replace":
                game.replace_relic(0)
        assert box.sold_out, "每個箱子開 3 次就沒了"
    for name in ("nothing", "gold", "potion", "weapon", "legend", "talent", "relic", "mimic"):
        getattr(boxes[2], f"win_{name}")(p, game, 100, 2.0)  # 每種結果都跑一次
        if game.state == "talent":
            game.choose_talent(0)
        if game.state == "relic_replace":
            game.replace_relic(0)
    mimic = next(m for m in game.monsters if isinstance(m, Mimic))
    assert mimic.active
    mimic.hp = 0
    gold_before = sum(1 for it in game.items if isinstance(it, Gold))
    game.update(DT, Controls())
    assert sum(1 for it in game.items if isinstance(it, Gold)) > gold_before, "擬態怪會掉金幣"
    print(f"[OK] 賭博商人：三種箱子、每箱 3 次且漲價、每種開箱結果都正常（9 次開箱：{outcomes}）")


def test_necromancer():
    game = fresh_game(0, depth=10, seed=6)
    boss = next(m for m in game.monsters if getattr(m, "is_boss", False))
    assert isinstance(boss, Necromancer), "第 10 層是死靈法師"
    assert isinstance(fresh_game(0, depth=15, seed=6).monsters[0], DemonLord), "第 15 層又是炎魔"
    arena = game.dmap.rooms[1]
    p = game.player
    p.x, p.y = tile_center((arena.x + 3, arena.center[1]))
    p.max_hp = p.hp = 99999
    game.update(DT, Controls())
    assert boss.active
    seen = set()
    for i in range(int(50 / DT)):
        if i == int(20 / DT):
            boss.hp = int(boss.max_hp * 0.45)   # 直接進第二階段
        game.update(DT, Bot(game, random.Random(2)).controls())
        seen.add(boss.state)
        boss.hp = max(boss.hp, boss.max_hp * 0.3)
        if game.state != "playing":
            break
    assert boss.phase == 2 and {"idle", "spikes", "fade"} <= seen, seen
    # 吸取：手下被吸收並回血
    boss.raise_dead(game, 3)
    boss.hp = boss.max_hp // 2
    boss.start_pattern("drain", game)
    hp = boss.hp
    for _ in range(int(1.8 / DT)):
        game.update(DT, Controls())
    assert boss.hp > hp and not boss.minions(game), "吸取後手下消失、Boss 回血"
    boss.hp = 0
    game.update(DT, Controls())
    game.update(DT, Controls())
    assert game.portal_open() and not game.monsters
    print(f"[OK] 死靈法師：第 10 層出現、招式 {sorted(seen)}、第二階段吸取手下回血、擊敗後傳送門開啟")


def test_save_new_features():
    game = find_event("demon")
    p = game.player
    for r in ALL_RELICS[:4]:
        p.add_relic(r, game)
    p.buffs["bloodlust"] = [2.0, 2]
    p.relic_state["Rhythm"] = {"n": 3}
    deal = next(it for it in game.items if isinstance(it, DemonDeal) and it.kind == "curse")
    p.x, p.y = deal.x, deal.y
    game.interact()
    game.pending_spawns = 2
    before = game.to_dict()
    save_system.save_game(game, 2)
    g2 = Game()
    g2.load_from_dict(save_system.load_game(2))
    assert g2.to_dict() == before, "遺物、詛咒、事件房、變異規則都要能存讀檔"
    gg = find_event("gamble")
    before = gg.to_dict()
    g3 = Game()
    g3.load_from_dict(before)
    assert g3.to_dict() == before
    print("[OK] 遺物、buff、詛咒武器、事件房、變異規則可正常存讀檔")


def test_music_tracks():
    """每個畫面挑對曲子（不需要音效裝置），音樂檔都在。"""
    from music import track_for, TRACKS, MUSIC_DIR
    assert all((MUSIC_DIR / f).exists() for f in TRACKS.values()), "assets/music 少了音樂檔"
    game = Game()
    assert track_for(game) == "menu"
    game.start_new_game(PLAYER_CLASSES[0], "測試")
    assert track_for(game) == "dungeon"
    for depth, key in ((5, "boss_DemonLord"), (10, "boss_Necromancer")):
        game.depth = depth
        game.new_floor()
        assert track_for(game) == "dungeon", "Boss 還沒出現前是地牢音樂"
        game.player.x, game.player.y = tile_center(game.dmap.rooms[1].center)
        game.update(DT, Controls())
        assert track_for(game) == key
    game.player.hp = 0
    game.on_player_death()
    assert track_for(game) is None
    print("[OK] 背景音樂：主選單 / 地牢 / 兩隻 Boss 各自的曲子 / 死亡時靜音")


def test_sfx_table():
    """音效表裡的檔案都在，程式裡用到的音效名稱都有定義（打錯字會變成沒聲音，很難發現）。"""
    import re
    import sfx
    root = Path(__file__).resolve().parent.parent
    for name, (files, volume, gap) in sfx.SOUNDS.items():
        for f in (files if isinstance(files, tuple) else (files,)):
            assert (sfx.SFX_DIR / f"{f}.wav").exists(), f"{name}: 少了 {f}.wav"
    src = "".join(p.read_text(encoding="utf-8") for p in root.glob("*.py"))
    used = set(re.findall(r'sfx\.play\("([a-z_0-9]+)"\)', src))
    used |= set(re.findall(r'(?:sound|skill_sound) = "([a-z_0-9]+)"', src))
    assert used <= set(sfx.SOUNDS), f"沒定義的音效：{used - set(sfx.SOUNDS)}"
    sfx.play("hit")   # 沒初始化時呼叫要安全
    print(f"[OK] 音效：{len(sfx.SOUNDS)} 種音效的檔案都在，程式用到的名稱都有定義")


def test_weapon_stars_and_rarity():
    from weapons import Daggers, Staff, TIER_POWER, roll_tier, tier_weights
    # 稀有度：傷害差距拉大、傳說機率低
    assert [round(Sword(tier=t).power, 1) for t in range(4)] == [round(7 * m, 1) for m in TIER_POWER]
    assert all(tier_weights(d)[3] <= 10 and sum(tier_weights(d)) == 100 for d in range(1, 40))
    rng = random.Random(1)
    rolls = [roll_tier(20, rng) for _ in range(5000)]
    assert 0.07 < rolls.count(3) / 5000 < 0.13, "深層傳說機率應該在 10% 左右"
    assert min(roll_tier(1, rng, min_tier=1) for _ in range(500)) == 1
    assert sum(roll_tier(1, rng) == 3 for _ in range(2000)) == 0, "第 1 層不會掉傳說"

    game = Game()
    game.start_new_game(PLAYER_CLASSES[0], "測試")
    p = game.player
    p.weapons = [Sword(tier=2), Bow(tier=1)]
    p.current = 1  # 交換時換掉目前這格（短弓）
    sword = p.weapons[0]
    base = sword.power

    from weapons import Weapon

    def pick(w):
        game.items = [it for it in game.items if not isinstance(it, Weapon)]  # 清掉換下來的武器
        w.x, w.y = p.x, p.y
        game.items.append(w)
        game.interact()

    # 不同種類 / 稀有度更高：照常交換，不會升星
    pick(Daggers(tier=0))
    assert any(isinstance(w, Daggers) for w in p.weapons) and sword in p.weapons and sword.stars == 0
    # 同種類、稀有度較低：不算重複，照常交換（換掉目前這格的飛刀）
    pick(Sword(tier=1))
    assert sword.stars == 0 and sword.copies == 0 and any(w.tier == 1 and isinstance(w, Sword) for w in p.weapons)
    p.weapons[1], p.current = Daggers(tier=0), 1
    # 同種類、同稀有度：升星（1、2、3 把各升一星）
    for i, n in enumerate([1, 2, 3]):
        for _ in range(n):
            pick(Sword(tier=2))
        assert sword.stars == i + 1 and sword.copies == 0, (i, sword.stars, sword.copies)
    assert sword.max_starred and abs(sword.power - base * 1.75) < 1e-9 and "★★★" in sword.name
    assert len(p.weapons) == 2 and not any(isinstance(it, Weapon) for it in game.items)
    # 滿星後分解成金幣
    gold = p.gold
    pick(Sword(tier=2))
    assert p.gold > gold and sword.stars == 3
    # 稀有度更高的同種類武器：照常交換
    p.current = p.weapons.index(sword)
    legend = Sword(tier=3)
    pick(legend)
    assert legend in p.weapons and sword not in p.weapons and sword in game.items
    # 詛咒武器不能當素材
    assert not legend.can_absorb(Sword(tier=3, curse="poor"))
    # 存讀檔保留星數
    sword.copies = 1
    from entity import Entity
    restored = Entity.from_dict(sword.to_dict())
    assert restored.stars == 3 and restored.copies == 1 and restored.power == sword.power
    print("[OK] 武器稀有度（傳說 ≤ 10%、倍率 ×1/1.5/2.2/3.2）與升星（1/2/3 把升一星、滿星分解）")


if __name__ == "__main__":
    test_map_generation()
    test_pathfinding()
    test_room_lock()
    test_boss()
    test_shop_and_talents()
    test_meta_progression()
    test_gameplay_and_save()
    test_leaderboard()
    test_ui_flow()
    test_relic_hooks()
    test_relic_slots_and_resonance()
    test_reroll_and_skip()
    test_room_variants()
    test_demon_deal()
    test_gambler()
    test_necromancer()
    test_save_new_features()
    test_music_tracks()
    test_sfx_table()
    test_weapon_stars_and_rarity()
    if len(sys.argv) > 1:
        screenshots(sys.argv[1])
    print("全部測試通過")
