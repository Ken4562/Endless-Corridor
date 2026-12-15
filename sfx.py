"""音效：遊戲各處呼叫 sfx.play("名稱")，名稱對應到 SOUNDS 表裡的檔案與音量。

音效檔在 assets/sfx/，來自 Juhani Junkala（SubspaceAudio）的
「The Essential Retro Video Game Sound Effects Collection [512 sounds]」（CC0），只挑了用到的幾十個。

設計：
- 模組層級的 play()：遊戲物件不用一路傳音效物件進去，呼叫一行就好。
- main.py 呼叫 init() 之後才真的會出聲；沒有初始化（例如自動測試、沒有音效裝置）時 play() 什麼都不做。
- 同一個音效短時間內只播一次（min_gap），避免一堆子彈同時命中時變成噪音。
- 音量 = 各音效自己的音量 × 設定裡的音效總音量（profile.sfx_volume，靜音為 0）。
"""
import random
import time

import pygame

from config import BASE_DIR

SFX_DIR = BASE_DIR / "assets" / "sfx"

# 名稱: (檔名或多個檔名（隨機挑一個）, 音量 0~1, 最短間隔秒數)
SOUNDS = {
    # ---- 武器與技能 ----
    "swing": ("sfx_wpn_sword1", 0.45, 0.05),
    "bow": ("sfx_wpn_sword3", 0.4, 0.05),
    "dagger": ("sfx_wpn_dagger", 0.5, 0.05),
    "cast": ("sfx_wpn_laser8", 0.3, 0.05),
    "whirl": ("sfx_wpn_sword2", 0.8, 0.1),
    "nova": ("sfx_wpn_laser3", 0.4, 0.1),
    "dash": ("sfx_movement_jump1", 0.5, 0.1),
    # ---- 戰鬥 ----
    "hit": (("sfx_damage_hit1", "sfx_damage_hit2"), 0.35, 0.04),
    "crit": ("sfx_damage_hit5", 0.55, 0.05),
    "kill": ("sfx_sounds_impact3", 0.5, 0.04),
    "explode": ("sfx_exp_shortest_soft1", 0.45, 0.06),
    "bomb": ("sfx_exp_short_hard1", 0.6, 0.1),
    "hurt": ("sfx_sounds_damage1", 0.7, 0.1),
    "death": ("sfx_deathscream_human1", 0.8, 0.5),
    "revive": ("sfx_sounds_powerup10", 0.8, 0.5),
    "enemy_shot": ("sfx_sounds_Blip1", 0.15, 0.08),
    "wave": ("sfx_exp_shortest_soft1", 0.35, 0.2),
    # ---- 遺物 ----
    "zap": ("sfx_wpn_laser10", 0.45, 0.1),
    "proc": ("sfx_sounds_Blip5", 0.3, 0.1),
    "resonance": ("sfx_sounds_fanfare3", 0.7, 0.5),
    # ---- 道具與商店 ----
    "coin": ("sfx_coin_double1", 0.3, 0.05),
    "potion": ("sfx_sounds_powerup2", 0.5, 0.2),
    "pickup": ("sfx_sounds_interaction1", 0.6, 0.1),
    "buy": ("sfx_coin_single1", 0.6, 0.1),
    "error": ("sfx_sounds_error2", 0.45, 0.35),
    "deal": ("sfx_sounds_negative2", 0.6, 0.3),
    "open_box": ("sfx_sounds_interaction5", 0.6, 0.1),
    "jackpot": ("sfx_coin_cluster1", 0.6, 0.2),
    "dud": ("sfx_sounds_error1", 0.5, 0.2),
    "mimic": ("sfx_deathscream_alien1", 0.55, 0.5),
    # ---- 房間與樓層 ----
    "door": ("sfx_movement_dooropen2", 0.6, 0.2),
    "rule": ("sfx_sound_bling", 0.5, 0.5),
    "tick": ("sfx_sounds_Blip1", 0.5, 0.5),
    "clear": ("sfx_sounds_fanfare1", 0.5, 0.3),
    "portal": ("sfx_movement_portal1", 0.6, 0.5),
    "levelup": ("sfx_sounds_fanfare2", 0.6, 0.3),
    "talent": ("sfx_sounds_powerup4", 0.5, 0.2),
    # ---- Boss ----
    "boss_appear": ("sfx_exp_double1", 0.7, 1.0),
    "boss_rage": ("sfx_exp_long2", 0.7, 1.0),
    "boss_stun": ("sfx_exp_medium1", 0.55, 0.5),
    "boss_die": ("sfx_exp_odd1", 0.8, 1.0),
    "warn": ("sfx_sounds_high1", 0.3, 0.15),
    "spike": ("sfx_sounds_impact10", 0.45, 0.1),
    "summon": ("sfx_sound_vaporizing", 0.45, 0.5),
    "teleport": ("sfx_movement_portal3", 0.5, 0.5),
    "drain": ("sfx_sounds_negative1", 0.5, 0.5),
    # ---- 介面 ----
    "menu_move": ("sfx_menu_move1", 0.5, 0.03),
    "menu_select": ("sfx_menu_select1", 0.45, 0.1),
    "pause_in": ("sfx_sounds_pause1_in", 0.5, 0.1),
    "pause_out": ("sfx_sounds_pause1_out", 0.5, 0.1),
}

_board = None


class SoundBoard:
    def __init__(self, profile):
        self.profile = profile
        self.sounds = {}
        self.last = {}
        pygame.mixer.set_num_channels(24)
        cache = {}
        for name, (files, volume, gap) in SOUNDS.items():
            files = files if isinstance(files, tuple) else (files,)
            loaded = []
            for f in files:
                if f not in cache:
                    cache[f] = pygame.mixer.Sound(str(SFX_DIR / f"{f}.wav"))
                loaded.append(cache[f])
            self.sounds[name] = (loaded, volume, gap)

    def play(self, name):
        if self.profile.sfx_muted or name not in self.sounds:
            return
        sounds, volume, gap = self.sounds[name]
        now = time.time()
        if now - self.last.get(name, 0.0) < gap:
            return
        self.last[name] = now
        channel = random.choice(sounds).play()
        if channel:
            channel.set_volume(volume * self.profile.sfx_volume)


def init(profile):
    """main.py 啟動時呼叫；失敗（沒有音效裝置、檔案壞掉）就維持無聲。"""
    global _board
    try:
        if not pygame.mixer.get_init():
            pygame.mixer.init()
        _board = SoundBoard(profile)
    except (pygame.error, FileNotFoundError):
        _board = None
    return _board


def play(name):
    if _board is not None:
        _board.play(name)


def enabled():
    return _board is not None
