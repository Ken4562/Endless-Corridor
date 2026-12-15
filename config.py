"""全域設定：畫面大小、地圖大小、顏色等常數。

畫面做法：遊戲世界先畫在一張低解析度的畫布（VIEW_W x VIEW_H），
再用最近鄰放大 SCALE 倍到視窗，就會得到清楚的像素風格。
UI 文字則直接畫在放大後的視窗上，中文才清楚。
"""
from pathlib import Path

# ---- 尺寸（單位：遊戲像素）----
TILE = 16                  # 每格 16x16 像素
MAP_W, MAP_H = 90, 64      # 地圖格數
VIEW_W, VIEW_H = 426, 240  # 攝影機看到的範圍
SCALE = 3                  # 放大倍率
SCREEN_W, SCREEN_H = VIEW_W * SCALE, VIEW_H * SCALE
FPS = 60

# ---- 遊戲參數 ----
NUM_SAVE_SLOTS = 3
LEADERBOARD_SIZE = 10
MAX_WEAPONS = 2            # 同時攜帶的武器數
BOSS_EVERY = 5             # 每幾層出現一次 Boss
SHOP_FLOORS = (2,)         # depth % BOSS_EVERY 為這些值的樓層有商店（第 2、7、12… 層）
EVENT_FLOORS = (4,)        # 這些樓層改成事件房：惡魔祭壇或賭博商人（第 4、9、14… 層）
MAX_RELICS = 5             # 遺物（觸發型天賦）欄位上限
VARIANT_MIN_DEPTH = 3      # 從第幾層開始出現房間變異規則
VARIANT_CHANCE = 0.4       # 每個戰鬥房間變異的機率
TIMED_ROOM_SECONDS = 20    # 限時房要撐過的秒數
MONSTER_HP_MULT = 1.5      # 怪物（含 Boss）血量倍率
BOSS_HP_MULT = 1.8         # Boss 額外血量倍率（疊在 MONSTER_HP_MULT 上）
BOSS_DAMAGE_BONUS = 2      # Boss 額外攻擊力
BOSS_IDLE_MULT = 0.7       # Boss 招式間空檔時間倍率（越小出招越頻繁）

# ---- 檔案路徑 ----
BASE_DIR = Path(__file__).resolve().parent
SAVE_DIR = BASE_DIR / "saves"
LEADERBOARD_FILE = BASE_DIR / "leaderboard.json"
PROFILE_FILE = BASE_DIR / "profile.json"      # 局外成長（靈魂石、永久強化）

# ---- UI 顏色 ----
BLACK = (0, 0, 0)
WHITE = (240, 240, 240)
GREY = (150, 150, 165)
DARK_GREY = (60, 60, 75)
RED = (235, 80, 75)
GREEN = (120, 220, 120)
BLUE = (90, 150, 245)
YELLOW = (250, 215, 90)
ORANGE = (250, 155, 60)
CYAN = (80, 225, 235)
PURPLE = (185, 115, 235)
GOLD = (250, 200, 60)
CURSE = (215, 70, 140)

BG_COLOR = (14, 12, 22)
PANEL_BG = (26, 22, 38)

