"""局外成長：每局結束依分數獲得「靈魂石」，在主選單的「局外強化」永久提升之後每一局的初始能力。
資料存在 profile.json，與存檔、排行榜分開。
"""
import json

import config

# (代號, 名稱, 每級效果說明, 最高等級, 基本價格)
UPGRADES = [
    ("hp", "生命強化", "初始最大 HP +4", 5, 15),
    ("power", "力量強化", "所有傷害 +5%", 5, 20),
    ("mp", "魔力強化", "初始最大 MP +15", 5, 15),
    ("wealth", "財富強化", "開局金幣 +25", 5, 10),
    ("luck", "幸運", "天賦多 1 個選項（3 選 1 → 4 選 1）", 1, 80),
]


def souls_for(score):
    return score // 40


class Profile:
    def __init__(self):
        self.souls = 0
        self.levels = {key: 0 for key, *_ in UPGRADES}
        self.fullscreen = False      # 畫面 / 音樂設定也一起記在這裡
        self.music_volume = 0.5
        self.music_muted = False
        self.sfx_volume = 0.8
        self.sfx_muted = False
        self.load()

    def load(self):
        try:
            with open(config.PROFILE_FILE, encoding="utf-8") as f:
                data = json.load(f)
            self.souls = int(data.get("souls", 0))
            self.fullscreen = bool(data.get("fullscreen", False))
            self.music_volume = float(data.get("music_volume", 0.5))
            self.music_muted = bool(data.get("music_muted", False))
            self.sfx_volume = float(data.get("sfx_volume", 0.8))
            self.sfx_muted = bool(data.get("sfx_muted", False))
            for key in self.levels:
                self.levels[key] = int(data.get("levels", {}).get(key, 0))
        except (OSError, ValueError):
            pass

    def save(self):
        with open(config.PROFILE_FILE, "w", encoding="utf-8") as f:
            json.dump({"souls": self.souls, "levels": self.levels, "fullscreen": self.fullscreen,
                       "music_volume": self.music_volume, "music_muted": self.music_muted,
                       "sfx_volume": self.sfx_volume, "sfx_muted": self.sfx_muted},
                      f, ensure_ascii=False, indent=2)

    def cost(self, key):
        base = next(u[4] for u in UPGRADES if u[0] == key)
        return base * (self.levels[key] + 1)

    def max_level(self, key):
        return next(u[3] for u in UPGRADES if u[0] == key)

    def buy(self, key):
        """回傳 (成功與否, 訊息)。"""
        if self.levels[key] >= self.max_level(key):
            return False, "已經是最高等級"
        price = self.cost(key)
        if self.souls < price:
            return False, f"靈魂石不足（需要 {price}）"
        self.souls -= price
        self.levels[key] += 1
        self.save()
        return True, "強化成功！"

    def add_souls(self, n):
        self.souls += n
        self.save()

    @property
    def talent_choices(self):
        return 3 + self.levels["luck"]

    def apply_to(self, player):
        lv = self.levels
        player.max_hp += 4 * lv["hp"]
        player.hp = player.max_hp
        player.damage_mult += 0.05 * lv["power"]
        player.max_mp += 15 * lv["mp"]
        player.mp = player.max_mp
        player.gold += 25 * lv["wealth"]
