"""Офлайн mock доставчик – САМО за демонстрация на интерфейса и smoke тестове.

Резултатите от mock режима НЕ са валидни за доклада (няма реален ИИ).
Mock използва набора eval/gold_items.json като банка с въпроси.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

_GOLD = Path(__file__).resolve().parent.parent / "eval" / "gold_items.json"


def _bank() -> list[dict]:
    return json.loads(_GOLD.read_text(encoding="utf-8"))


def _count(user: str, label: str, default: int) -> int:
    m = re.search(label + r"\s*[:=]\s*(\d+)", user)
    return int(m.group(1)) if m else default


def _q(item: dict, i: int, with_calc: bool = True) -> dict:
    q = {"id": i, "type": "mcq", "subtopic": item["subtopic"], "difficulty": item["difficulty"],
         "question": item["question"], "options": list(item["options"]),
         "correct_index": item["correct_index"], "explanation": item["explanation"]}
    if with_calc:
        q["calc_expr"] = item["calc_expr"]
    return q


def mock_complete(task: str, system: str, user: str) -> str:
    bank = _bank()
    if task in ("gen_test", "baseline_test", "gen_one"):
        n = _count(user, "N_MCQ", 5) if task != "gen_one" else 1
        qs = [_q(bank[i % len(bank)], i + 1, with_calc=(task != "baseline_test")) for i in range(n)]
        for q in qs:
            if task != "baseline_test":
                q["type"] = "mcq"
        n_open = _count(user, "N_OPEN", 0) if task == "gen_test" else 0
        for j in range(n_open):
            qs.append({"id": n + j + 1, "type": "open", "subtopic": "Основни понятия", "difficulty": "medium",
                       "question": "Обяснете със свои думи закона на Ом и дайте пример за приложението му.",
                       "model_answer": "Токът през проводник е правопропорционален на напрежението и обратнопропорционален на съпротивлението: I = U/R.",
                       "rubric": ["Формулира I = U/R", "Посочва мерни единици", "Дава пример"]})
        if task == "gen_one":
            return json.dumps(qs[0], ensure_ascii=False)
        return json.dumps({"title": "Тест (mock)", "questions": qs}, ensure_ascii=False)
    if task == "gen_explanation":
        return json.dumps({
            "title": "Закон на Ом (mock)", "summary": "Демонстрационно обяснение от mock режима.",
            "sections": [{"heading": "Основна идея", "body": "Токът I през резистор е равен на отношението U/R."}],
            "key_formulas": [{"name": "Закон на Ом", "formula": "I = U / R", "meaning": "ток = напрежение / съпротивление"}],
            "common_mistakes": ["Смесване на последователно и паралелно свързване."],
            "self_check": ["Колко е токът при 12 V и 4 Ω?"]}, ensure_ascii=False)
    if task == "gen_exercises":
        n = _count(user, "N_EXERCISES", 3)
        ex = []
        for i in range(n):
            it = bank[i % len(bank)]
            ans = it["options"][it["correct_index"]]
            ex.append({"id": i + 1, "difficulty": it["difficulty"], "subtopic": it["subtopic"],
                       "statement": it["question"], "hints": ["Запишете формулата."],
                       "solution_steps": [it["explanation"]], "final_answer": ans, "calc_expr": it["calc_expr"]})
        return json.dumps({"exercises": ex}, ensure_ascii=False)
    if task == "solve":
        m = re.search(r"QUESTION_JSON:\s*(\{[^\n]*\})", user)
        qj = json.loads(m.group(1))
        stem = qj["question"]
        for it in bank:
            if it["question"] == stem:
                right = it["options"][it["correct_index"]]
                idx = qj["options"].index(right)
                return json.dumps({"reasoning": "mock", "answer": "ABCD"[idx], "confidence": 0.9})
        return json.dumps({"reasoning": "mock", "answer": "A", "confidence": 0.3})
    if task in ("judge", "review"):
        return json.dumps({"correct": True, "issues": []})
    return "{}"
