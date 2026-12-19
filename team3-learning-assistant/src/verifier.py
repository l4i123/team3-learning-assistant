"""Слой за проверка на фактическата коректност на генерираните материали.

Три независими механизма:
 1. структурна проверка (формат, 4 опции, валиден ключ, без дубликати);
 2. програмна числова проверка – `calc_expr` се изчислява безопасно и се сравнява с числото в верния отговор;
 3. "сляпо решаване" – втори LLM извикване решава въпроса БЕЗ ключа (с разбъркани опции);
    несъвпадение с ключа => въпросът се маркира като спорен.
За отворени въпроси и упражнения се използва LLM-съдия.
"""
from __future__ import annotations

import json
import random

from . import prompts as P
from .llm import LLMClient, LLMError
from .safe_eval import close, first_number, safe_eval

STATUS_OK, STATUS_DISPUTED, STATUS_INVALID, STATUS_UNCHECKED = "verified", "disputed", "invalid", "unchecked"


# ---------------------------------------------------------------- 1. структура
def check_structure(q: dict) -> list[str]:
    problems = []
    if not str(q.get("question", "")).strip():
        problems.append("празен текст на въпроса")
    if q.get("type", "mcq") == "mcq":
        opts = q.get("options")
        if not isinstance(opts, list) or len(opts) != 4:
            problems.append("очакват се точно 4 опции")
        else:
            norm = [str(o).strip().lower() for o in opts]
            if len(set(norm)) != 4:
                problems.append("дублирани опции")
            if any(not o for o in norm):
                problems.append("празна опция")
        ci = q.get("correct_index")
        if not isinstance(ci, int) or isinstance(ci, bool) or not (0 <= ci <= 3):
            problems.append("невалиден correct_index")
    else:
        if not str(q.get("model_answer", "")).strip():
            problems.append("липсва model_answer")
    return problems


# ---------------------------------------------------------------- 2. числова проверка
def numeric_check(q: dict) -> dict:
    expr = q.get("calc_expr")
    res = {"applicable": False, "ok": None, "expected": None, "got": None, "msg": ""}
    if not expr or q.get("type", "mcq") != "mcq" or check_structure(q):
        return res
    try:
        expected = safe_eval(str(expr))
    except Exception as e:  # noqa: BLE001
        res.update(msg=f"calc_expr не може да се изчисли: {e}")
        return res
    got = first_number(q["options"][q["correct_index"]])
    if got is None:
        res.update(msg="във верния отговор няма число")
        return res
    res.update(applicable=True, expected=expected, got=got, ok=close(expected, got))
    if not res["ok"]:
        res["msg"] = f"изчислено {expected:g}, а ключът съдържа {got:g}"
    return res


# ---------------------------------------------------------------- 3. сляпо решаване
def blind_solve(llm: LLMClient, q: dict, seed: int = 0, reference: str | None = None) -> dict:
    res = {"applicable": False, "ok": None, "solver_index": None, "confidence": None, "reasoning": "", "msg": ""}
    if q.get("type", "mcq") != "mcq" or check_structure(q):
        return res
    perm = list(range(4))
    random.Random(seed).shuffle(perm)
    shown = [q["options"][i] for i in perm]
    qjson = json.dumps({"question": q["question"], "options": shown}, ensure_ascii=False)
    ref = P.REFERENCE_BLOCK.format(reference=reference) if reference else ""
    try:
        out = llm.complete_json(P.SYSTEM_SOLVER, P.SOLVE_PROMPT.format(qjson=qjson, reference=ref),
                               task="solve", temperature=0)
        letter = str(out.get("answer", "")).strip().upper()[:1]
        idx = "ABCD".index(letter)
    except (LLMError, ValueError, AttributeError) as e:
        res.update(applicable=True, msg=f"решаването не успя: {e}")
        return res
    orig = perm[idx]
    res.update(applicable=True, solver_index=orig, ok=(orig == q["correct_index"]),
               confidence=out.get("confidence"), reasoning=str(out.get("reasoning", ""))[:500])
    if not res["ok"]:
        res["msg"] = "независимо решение не съвпада с ключа"
    return res


# ---------------------------------------------------------------- LLM съдия
def judge(llm: LLMClient, item: dict, kind: str, reference: str | None = None) -> dict:
    tmpl = P.JUDGE_EXERCISE_PROMPT if kind == "exercise" else P.JUDGE_OPEN_PROMPT
    ref = P.REFERENCE_BLOCK.format(reference=reference) if reference else ""
    slim = {k: v for k, v in item.items() if k not in ("verification",)}
    try:
        out = llm.complete_json(P.SYSTEM_JUDGE, tmpl.format(qjson=json.dumps(slim, ensure_ascii=False), reference=ref),
                               task="judge", temperature=0)
        return {"ok": bool(out.get("correct", False)), "issues": [str(x) for x in out.get("issues", [])]}
    except LLMError as e:
        return {"ok": None, "issues": [f"съдията не успя: {e}"]}


def review_text(llm: LLMClient, explanation: dict) -> dict:
    try:
        out = llm.complete_json(P.SYSTEM_JUDGE, P.REVIEW_TEXT_PROMPT.format(
            tjson=json.dumps(explanation, ensure_ascii=False)), task="review", temperature=0)
        return {"ok": bool(out.get("correct", False)), "issues": [str(x) for x in out.get("issues", [])]}
    except LLMError as e:
        return {"ok": None, "issues": [f"прегледът не успя: {e}"]}


# ---------------------------------------------------------------- общ вход
def combine(structure, numeric, blind, judged=None) -> tuple[str, list[str]]:
    reasons = list(structure)
    if structure:
        return STATUS_INVALID, reasons
    flagged = False
    ran = False
    if numeric and numeric["applicable"]:
        ran = True
        if numeric["ok"] is False:
            flagged = True
            reasons.append("числова проверка: " + numeric["msg"])
    if blind and blind["applicable"] and blind["ok"] is not None:
        ran = True
        if blind["ok"] is False:
            flagged = True
            reasons.append("сляпо решаване: " + blind["msg"])
    if judged is not None and judged["ok"] is not None:
        ran = True
        if not judged["ok"]:
            flagged = True
            reasons += ["съдия: " + i for i in judged["issues"]]
    if flagged:
        return STATUS_DISPUTED, reasons
    return (STATUS_OK if ran else STATUS_UNCHECKED), reasons


def verify_question(llm: LLMClient | None, q: dict, use_numeric: bool = True, use_blind: bool = True,
                    reference: str | None = None, seed: int = 0) -> dict:
    structure = check_structure(q)
    numeric = numeric_check(q) if use_numeric else None
    blind = blind_solve(llm, q, seed, reference) if (use_blind and llm and not structure) else None
    judged = None
    if llm and use_blind and q.get("type") == "open" and not structure:
        judged = judge(llm, q, "open", reference)
    status, reasons = combine(structure, numeric, blind, judged)
    return {"status": status, "reasons": reasons, "structure": structure, "numeric": numeric,
            "blind": blind, "judge": judged}


def verify_exercise(llm: LLMClient | None, ex: dict) -> dict:
    numeric = {"applicable": False, "ok": None, "msg": ""}
    if ex.get("calc_expr"):
        try:
            expected = safe_eval(str(ex["calc_expr"]))
            got = first_number(ex.get("final_answer", ""))
            if got is not None:
                ok = close(expected, got)
                numeric = {"applicable": True, "ok": ok, "expected": expected, "got": got,
                           "msg": "" if ok else f"изчислено {expected:g}, а отговорът съдържа {got:g}"}
        except Exception as e:  # noqa: BLE001
            numeric["msg"] = str(e)
    judged = judge(llm, ex, "exercise") if llm else None
    status, reasons = combine([], numeric, None, judged)
    return {"status": status, "reasons": reasons, "numeric": numeric, "judge": judged}
