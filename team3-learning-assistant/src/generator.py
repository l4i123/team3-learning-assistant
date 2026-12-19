"""Генериране на учебни материали (обяснения, упражнения, тестове) + верифициран pipeline."""
from __future__ import annotations

import json
import random
import time
from typing import Callable

from . import prompts as P
from .llm import LLMClient, LLMError
from .profile import profile_prompt_vars
from .verifier import (STATUS_OK, check_structure, review_text, verify_exercise, verify_question)


def _ctx(profile: dict, topic: str, reference: str | None, lang: str):
    profile_txt = P.PROFILE_BLOCK.format(**profile_prompt_vars(profile, topic))
    ref = P.REFERENCE_BLOCK.format(reference=reference.strip()[:12000]) if reference and reference.strip() else ""
    return profile_txt, ref, P.LANG_NAMES.get(lang, "Bulgarian")


def shuffle_options(q: dict, rng: random.Random) -> dict:
    """Разбърква опциите в кода (LLM често слага верния отговор на една и съща позиция)."""
    if q.get("type", "mcq") != "mcq" or check_structure(q):
        return q
    correct = q["options"][q["correct_index"]]
    opts = list(q["options"])
    rng.shuffle(opts)
    q["options"], q["correct_index"] = opts, opts.index(correct)
    return q


def _normalize(q: dict, i: int) -> dict:
    q = dict(q)
    q["id"] = i
    q.setdefault("type", "mcq")
    q.setdefault("subtopic", "")
    q.setdefault("difficulty", "medium")
    if q["type"] == "mcq":
        q["options"] = [str(o) for o in q.get("options", [])]
        ci = q.get("correct_index")
        if isinstance(ci, str) and ci.strip().isdigit():
            q["correct_index"] = int(ci)
    return q


# ---------------------------------------------------------------- обяснение
def generate_explanation(llm: LLMClient, topic: str, profile: dict, reference: str | None = None,
                         lang: str = "bg", verify: bool = True) -> dict:
    ptxt, ref, language = _ctx(profile, topic, reference, lang)
    data = llm.complete_json(P.SYSTEM_AUTHOR, P.EXPLANATION_PROMPT.format(
        topic=topic, profile=ptxt, reference=ref, language=language), task="gen_explanation")
    data["review"] = review_text(llm, data) if verify else None
    return data


def explanation_to_markdown(e: dict) -> str:
    out = [f"# {e.get('title', '')}", "", e.get("summary", ""), ""]
    for s in e.get("sections", []):
        out += [f"## {s.get('heading', '')}", s.get("body", ""), ""]
    if e.get("key_formulas"):
        out += ["## Ключови формули", ""]
        out += [f"- **{f.get('name')}**: `{f.get('formula')}` — {f.get('meaning')}" for f in e["key_formulas"]]
        out.append("")
    if e.get("common_mistakes"):
        out += ["## Типични грешки", ""] + [f"- {m}" for m in e["common_mistakes"]] + [""]
    if e.get("self_check"):
        out += ["## Въпроси за самопроверка", ""] + [f"{i}. {m}" for i, m in enumerate(e["self_check"], 1)]
    return "\n".join(out)


# ---------------------------------------------------------------- упражнения
def generate_exercises(llm: LLMClient, topic: str, profile: dict, n: int = 3, reference: str | None = None,
                       lang: str = "bg", verify: bool = True) -> list[dict]:
    ptxt, ref, language = _ctx(profile, topic, reference, lang)
    data = llm.complete_json(P.SYSTEM_AUTHOR, P.EXERCISES_PROMPT.format(
        topic=topic, profile=ptxt, reference=ref, language=language, n=n), task="gen_exercises")
    items = data.get("exercises", data if isinstance(data, list) else [])
    for i, ex in enumerate(items, 1):
        ex["id"] = i
        if verify:
            ex["verification"] = verify_exercise(llm, ex)
    return items


# ---------------------------------------------------------------- тест: базова линия
def generate_test_baseline(llm: LLMClient, topic: str, n: int = 5, lang: str = "bg") -> dict:
    """Базов метод: един прост промпт, без калкулационен израз, без разбъркване, без проверка."""
    data = llm.complete_json("Return only JSON.", P.BASELINE_PROMPT.format(
        topic=topic, n=n, language=P.LANG_NAMES.get(lang, "Bulgarian")), task="baseline_test")
    qs = data.get("questions", data if isinstance(data, list) else [])
    return {"title": f"Baseline: {topic}", "topic": topic,
            "questions": [_normalize(q, i) for i, q in enumerate(qs, 1)]}


# ---------------------------------------------------------------- тест: пълен pipeline
def _verify_all(llm, questions, reference, progress, label=""):
    for i, q in enumerate(questions):
        q["verification"] = verify_question(llm, q, reference=reference, seed=q["id"] * 7 + 1)
        if progress:
            progress(f"{label}проверка {i + 1}/{len(questions)}: {q['verification']['status']}")


def build_test(llm: LLMClient, topic: str, profile: dict, n_mcq: int = 5, n_open: int = 0,
               reference: str | None = None, lang: str = "bg", verify: bool = True, max_repairs: int = 1,
               seed: int = 42, progress: Callable[[str], None] | None = None) -> dict:
    t0, calls0 = time.time(), llm.stats["calls"]
    ptxt, ref, language = _ctx(profile, topic, reference, lang)
    if progress:
        progress("генериране на въпроси…")
    data = llm.complete_json(P.SYSTEM_AUTHOR, P.TEST_PROMPT.format(
        topic=topic, profile=ptxt, reference=ref, language=language, n_mcq=n_mcq, n_open=n_open),
        task="gen_test", max_tokens=6000)
    raw = data.get("questions", data if isinstance(data, list) else [])
    rng = random.Random(seed)
    questions = [shuffle_options(_normalize(q, i), rng) for i, q in enumerate(raw, 1)]

    if verify:
        _verify_all(llm, questions, reference, progress)
        for q in questions:
            q["first_pass_status"] = q["verification"]["status"]
            attempts = 0
            while q["verification"]["status"] != STATUS_OK and q.get("type") == "mcq" and attempts < max_repairs:
                attempts += 1
                if progress:
                    progress(f"поправка на въпрос {q['id']} (опит {attempts})…")
                try:
                    new = llm.complete_json(P.SYSTEM_AUTHOR, P.ONE_QUESTION_PROMPT.format(
                        topic=topic, subtopic=q.get("subtopic", ""), difficulty=q.get("difficulty", "medium"),
                        bad=json.dumps({"question": q["question"]}, ensure_ascii=False), reference=ref,
                        language=language), task="gen_one")
                except LLMError:
                    break
                new = shuffle_options(_normalize(new, q["id"]), rng)
                new["verification"] = verify_question(llm, new, reference=reference, seed=q["id"] * 7 + 1 + attempts)
                new["first_pass_status"] = q["first_pass_status"]
                new["repair_attempts"] = attempts
                q.clear()
                q.update(new)
    summary = {s: sum(1 for q in questions if q.get("verification", {}).get("status") == s)
               for s in ("verified", "disputed", "invalid", "unchecked")}
    return {"title": data.get("title", f"Тест: {topic}"), "topic": topic, "questions": questions,
            "summary": summary, "seconds": round(time.time() - t0, 2), "llm_calls": llm.stats["calls"] - calls0,
            "model": f"{llm.provider}:{llm.model}"}
