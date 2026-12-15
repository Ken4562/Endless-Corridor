"""背景音樂：依目前的畫面自動挑曲子，換曲時淡出再淡入。

    主選單、職業選擇、排行榜…   menu       平靜
    地牢探索                    dungeon    安靜、低調
    Boss 出現後                 boss_<Boss 類別名>（深淵炎魔、死靈法師各一首）
    死亡結算畫面                 不放音樂

音樂檔在 assets/music/（CC0，見 README「素材來源」）。音量與靜音記在 profile.json。
沒有音效裝置（例如自動測試）時 MusicPlayer.create() 回傳 None，遊戲照常運作。
"""
import time

import pygame

from config import BASE_DIR

MUSIC_DIR = BASE_DIR / "assets" / "music"
TRACKS = {
    "menu": "menu_truth.mp3",
    "dungeon": "dungeon_quiet_spy.mp3",
    "boss_DemonLord": "boss_danger_strong_boss.mp3",
    "boss_Necromancer": "boss_infinite_darkness.mp3",
}
MENU_STATES = ("menu", "class_select", "name_input", "upgrades", "leaderboard")
FADE_OUT = 0.6     # 換曲時舊曲淡出秒數
FADE_IN_MS = 1200


def track_for(game):
    """目前的畫面該放哪一首（None = 不放）。"""
    if game.state == "game_over":
        return None
    if game.state in MENU_STATES or game.player is None or (game.state == "slots" and game.slot_return == "menu"):
        return "menu"
    boss = game.active_boss()
    if boss:
        key = f"boss_{type(boss).__name__}"
        return key if key in TRACKS else "boss_DemonLord"
    return "dungeon"


class MusicPlayer:
    def __init__(self, profile):
        self.profile = profile
        self.current = None       # 正在放的曲子代號
        self.pending = None       # 淡出結束後要換上的曲子
        self.switch_at = 0.0
        self.apply_volume()

    @classmethod
    def create(cls, profile):
        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init()
        except pygame.error:
            return None
        return cls(profile)

    # ---- 音量 ----
    def apply_volume(self):
        pygame.mixer.music.set_volume(0.0 if self.profile.music_muted else self.profile.music_volume)

    def toggle_mute(self):
        self.profile.music_muted = not self.profile.music_muted
        self.apply_volume()
        self.profile.save()

    def change_volume(self, delta):
        p = self.profile
        p.music_volume = round(min(1.0, max(0.0, p.music_volume + delta)), 1)
        p.music_muted = False
        self.apply_volume()
        p.save()

    def label(self):
        p = self.profile
        return "關" if p.music_muted else f"{round(p.music_volume * 100)}%"

    # ---- 每幀呼叫 ----
    def update(self, game):
        want = track_for(game)
        now = time.time()
        if self.pending is not None:          # 正在淡出，時間到才換
            if want != self.pending[0]:
                self.pending = (want,)
            if now >= self.switch_at:
                self.start(self.pending[0])
                self.pending = None
            return
        if want == self.current:
            return
        if self.current is not None and pygame.mixer.music.get_busy():
            pygame.mixer.music.fadeout(int(FADE_OUT * 1000))
            self.pending = (want,)
            self.switch_at = now + FADE_OUT
        else:
            self.start(want)

    def start(self, key):
        self.current = key
        if key is None:
            pygame.mixer.music.stop()
            return
        try:
            pygame.mixer.music.load(str(MUSIC_DIR / TRACKS[key]))
        except pygame.error:      # 檔案不見了就安靜地跳過
            return
        self.apply_volume()
        pygame.mixer.music.play(loops=-1, fade_ms=FADE_IN_MS)
