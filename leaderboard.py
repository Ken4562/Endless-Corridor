"""排行榜：保留分數最高的前 N 筆，存在 leaderboard.json。"""
import json

from config import LEADERBOARD_FILE, LEADERBOARD_SIZE


def load_scores():
    try:
        with open(LEADERBOARD_FILE, encoding="utf-8") as f:
            scores = json.load(f)
        return scores if isinstance(scores, list) else []
    except (OSError, json.JSONDecodeError):
        return []


def add_score(entry):
    """加入一筆成績，回傳名次（1 起算）；沒擠進排行榜回傳 None。"""
    scores = load_scores()
    scores.append(entry)
    scores.sort(key=lambda e: e["score"], reverse=True)
    scores = scores[:LEADERBOARD_SIZE]
    with open(LEADERBOARD_FILE, "w", encoding="utf-8") as f:
        json.dump(scores, f, ensure_ascii=False, indent=2)
    for i, e in enumerate(scores):
        if e is entry:
            return i + 1
    return None
