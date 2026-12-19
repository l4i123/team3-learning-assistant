"""Профил на обучаемия: ниво, цел, история на отговорите и слаби подтеми (персонализация)."""
from __future__ import annotations

import json
from pathlib import Path

PROFILE_PATH = Path(__file__).resolve().parent.parent / "data" / "profile.json"
LEVELS = {"beginner": "начинаещ", "intermediate": "средно ниво", "advanced": "напреднал"}


def default_profile() -> dict:
    return {"name": "Студент", "level": "intermediate", "goal": "Подготовка за изпит", "stats": {}}


def load_profile(path: Path = PROFILE_PATH) -> dict:
    if path.exists():
        try:
            return {**default_profile(), **json.loads(path.read_text(encoding="utf-8"))}
        except json.JSONDecodeError:
            pass
    return default_profile()


def save_profile(profile: dict, path: Path = PROFILE_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(profile, ensure_ascii=False, indent=2), encoding="utf-8")


def record_results(profile: dict, topic: str, results: list[tuple[str, bool]]) -> dict:
    """results: списък от (подтема, вярно/грешно)."""
    topic_stats = profile.setdefault("stats", {}).setdefault(topic, {})
    for sub, ok in results:
        s = topic_stats.setdefault(sub or "общо", {"asked": 0, "correct": 0})
        s["asked"] += 1
        s["correct"] += int(ok)
    return profile


def weak_subtopics(profile: dict, topic: str, k: int = 3, threshold: float = 0.7) -> list[str]:
    stats = profile.get("stats", {}).get(topic, {})
    scored = [(v["correct"] / v["asked"], sub) for sub, v in stats.items() if v["asked"] >= 1]
    scored = [x for x in scored if x[0] < threshold]
    return [sub for _, sub in sorted(scored)[:k]]


def profile_prompt_vars(profile: dict, topic: str) -> dict:
    weak = weak_subtopics(profile, topic)
    return {"level": profile.get("level", "intermediate"), "goal": profile.get("goal", ""),
            "weak": ", ".join(weak) if weak else "none"}
