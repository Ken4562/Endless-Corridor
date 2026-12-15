"""存檔 / 讀檔：把整個遊戲狀態轉成 JSON 存在 saves/slotN.json。"""
import json
import os
import time

import boss      # noqa: F401  匯入子類別，讓它們登記到 ENTITY_REGISTRY
import events    # noqa: F401
import items     # noqa: F401
import monsters  # noqa: F401
import player    # noqa: F401
import weapons   # noqa: F401
from config import SAVE_DIR

SAVE_VERSION = 4  # 存檔格式改變時 +1，舊存檔會被視為不可讀取，而不是讀到一半當掉


def slot_path(slot):
    return SAVE_DIR / f"slot{slot}.json"


def save_game(game, slot):
    SAVE_DIR.mkdir(parents=True, exist_ok=True)
    data = game.to_dict()
    data["version"] = SAVE_VERSION
    data["saved_at"] = time.strftime("%Y-%m-%d %H:%M")
    path = slot_path(slot)
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, path)  # 先寫暫存檔再取代，避免寫到一半當機毀損存檔


def load_game(slot):
    path = slot_path(slot)
    if not path.exists():
        return None
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError):
        return None
    if data.get("version") != SAVE_VERSION:
        return None
    return data


def slot_summary(slot):
    data = load_game(slot)
    if data is None:
        return None
    s = data["summary"]
    return f"{s['name']}（{s['class']}）第 {s['depth']} 層  Lv{s['level']}  {data['saved_at']}"
