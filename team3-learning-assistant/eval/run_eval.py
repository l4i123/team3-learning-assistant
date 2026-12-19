"""Експериментална оценка на Отбор 3.

Експеримент 1 (verifier)   – колко добре верификаторът открива ГРЕШЕН ключ (24 случая: 12 верни + 12 с умишлено грешен ключ).
Експеримент 2 (generation) – базов метод (един промпт) срещу пълен pipeline (структуриран промпт + проверка + поправка)
                             върху 12 теми; генерира и таблица за ЕКСПЕРТНА оценка.
Оценка на експертния лист  – `score-expert results/expert_rating.csv`

Използване (от корена на проекта):
  python eval/run_eval.py verifier
  python eval/run_eval.py generation --n 5
  python eval/run_eval.py all
  python eval/run_eval.py score-expert eval/results/expert_rating.csv
  Добавете --provider gemini --model ... за избор на доставчик (иначе се чете от .env).
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.generator import build_test, generate_test_baseline  # noqa: E402
from src.llm import LLMClient  # noqa: E402
from src.profile import default_profile  # noqa: E402
from src.verifier import (STATUS_OK, blind_solve, check_structure, numeric_check, verify_question)  # noqa: E402

EVAL = ROOT / "eval"
RESULTS = EVAL / "results"


def corrupt(item: dict, k: int) -> dict:
    """Умишлено грешен ключ: сочи към различна (грешна) опция."""
    bad = dict(item)
    bad["correct_index"] = (item["correct_index"] + 1 + (k % 3)) % 4
    return bad


def prf(tp, fp, fn, tn):
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * p * r / (p + r) if p + r else 0.0
    far = fp / (fp + tn) if fp + tn else 0.0
    return {"TP": tp, "FP": fp, "FN": fn, "TN": tn, "precision": round(p, 3), "recall": round(r, 3),
            "F1": round(f1, 3), "false_alarm_rate": round(far, 3)}


# ------------------------------------------------------------------ експеримент 1
def run_verifier(llm: LLMClient) -> dict:
    gold = json.loads((EVAL / "gold_items.json").read_text(encoding="utf-8"))
    cases = []
    for k, it in enumerate(gold):
        cases.append((it, False))
        cases.append((corrupt(it, k), True))
    rows = []
    for n, (item, is_wrong) in enumerate(cases):
        q = dict(item, type="mcq")
        t0 = time.time()
        blind = blind_solve(llm, q, seed=n)
        dt = time.time() - t0
        num = numeric_check(q)
        rows.append({"case": f"{item['id']}-{'WRONG' if is_wrong else 'ok'}", "is_wrong_key": is_wrong,
                     "numeric_flag": num["ok"] is False, "numeric_applicable": num["applicable"],
                     "blind_flag": blind["ok"] is False, "blind_solver_index": blind["solver_index"],
                     "blind_reasoning": blind["reasoning"], "seconds": round(dt, 2)})
    configs = {
        "A: без проверка (базов)": lambda r: False,
        "B: само сляпо решаване (LLM)": lambda r: r["blind_flag"],
        "C: само числова проверка": lambda r: r["numeric_flag"],
        "D: комбинирана (B или C)": lambda r: r["blind_flag"] or r["numeric_flag"],
    }
    summary = {}
    for name, fn in configs.items():
        tp = sum(1 for r in rows if r["is_wrong_key"] and fn(r))
        fn_ = sum(1 for r in rows if r["is_wrong_key"] and not fn(r))
        fp = sum(1 for r in rows if not r["is_wrong_key"] and fn(r))
        tn = sum(1 for r in rows if not r["is_wrong_key"] and not fn(r))
        summary[name] = prf(tp, fp, fn_, tn)
    out = {"model": f"{llm.provider}:{llm.model}", "n_cases": len(rows), "summary": summary, "rows": rows,
           "avg_seconds_blind": round(sum(r["seconds"] for r in rows) / len(rows), 2)}
    return out


# ------------------------------------------------------------------ експеримент 2
def run_generation(llm: LLMClient, n: int) -> dict:
    topics = json.loads((EVAL / "topics.json").read_text(encoding="utf-8"))
    per_topic, expert_rows = [], []
    for t in topics:
        profile = dict(default_profile(), level=t["level"])
        # --- базов метод
        c0, t0 = llm.stats["calls"], time.time()
        try:
            base = generate_test_baseline(llm, t["topic"], n)
            base_err = None
        except Exception as e:  # noqa: BLE001
            base, base_err = {"questions": []}, str(e)
        base_secs, base_calls = time.time() - t0, llm.stats["calls"] - c0
        # независима проверка на базовите въпроси със същия верификатор
        for q in base["questions"]:
            q["verification"] = verify_question(llm, q, seed=q["id"] * 7 + 1)
        # --- пълен pipeline
        try:
            pipe = build_test(llm, t["topic"], profile, n_mcq=n, verify=True, max_repairs=1)
            pipe_err = None
        except Exception as e:  # noqa: BLE001
            pipe, pipe_err = {"questions": [], "seconds": 0, "llm_calls": 0}, str(e)

        def stats(qs, first_pass=False):
            m = len(qs)
            if not m:
                return {"n": 0}
            key = (lambda q: q.get("first_pass_status", q["verification"]["status"])) if first_pass \
                else (lambda q: q["verification"]["status"])
            return {"n": m,
                    "schema_valid_rate": round(sum(1 for q in qs if not check_structure(q)) / m, 3),
                    "verified_rate": round(sum(1 for q in qs if key(q) == STATUS_OK) / m, 3),
                    "flagged_rate": round(sum(1 for q in qs if key(q) != STATUS_OK) / m, 3)}

        per_topic.append({
            "id": t["id"], "topic": t["topic"], "baseline_error": base_err, "pipeline_error": pipe_err,
            "baseline": {**stats(base["questions"]), "seconds": round(base_secs, 2), "llm_calls": base_calls},
            "pipeline_first_pass": stats(pipe["questions"], first_pass=True),
            "pipeline_final": {**stats(pipe["questions"]), "seconds": pipe.get("seconds"),
                               "llm_calls": pipe.get("llm_calls")},
        })
        for cfg, qs in (("baseline", base["questions"]), ("pipeline", pipe["questions"])):
            for q in qs:
                opts = q.get("options", [])
                ci = q.get("correct_index")
                expert_rows.append({
                    "config": cfg, "topic_id": t["id"], "topic": t["topic"], "q_id": q["id"],
                    "question": q.get("question", ""),
                    "options": " | ".join(f"{'ABCD'[i]}) {o}" for i, o in enumerate(opts[:4])),
                    "key": "ABCD"[ci] if isinstance(ci, int) and 0 <= ci < 4 else "?",
                    "auto_status": q.get("verification", {}).get("status", ""),
                    "expert_correct(1/0)": "", "expert_comment": ""})
        (RESULTS / "raw").mkdir(parents=True, exist_ok=True)
        (RESULTS / "raw" / f"{t['id']}.json").write_text(
            json.dumps({"baseline": base, "pipeline": pipe}, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"  {t['id']} готово", file=sys.stderr)

    def avg(path):
        vals = []
        for r in per_topic:
            d = r
            for p in path[:-1]:
                d = d[p]
            if path[-1] in d and d[path[-1]] is not None:
                vals.append(d[path[-1]])
        return round(sum(vals) / len(vals), 3) if vals else None

    agg = {}
    for cfg in ("baseline", "pipeline_first_pass", "pipeline_final"):
        agg[cfg] = {m: avg([cfg, m]) for m in ("schema_valid_rate", "verified_rate", "flagged_rate")}
    for cfg in ("baseline", "pipeline_final"):
        agg[cfg]["avg_seconds"] = avg([cfg, "seconds"])
        agg[cfg]["avg_llm_calls"] = avg([cfg, "llm_calls"])
    with open(RESULTS / "expert_rating.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(expert_rows[0].keys()) if expert_rows else ["config"])
        w.writeheader()
        w.writerows(expert_rows)
    return {"model": f"{llm.provider}:{llm.model}", "n_per_topic": n, "aggregate": agg, "per_topic": per_topic,
            "tokens": {"input": llm.stats["input_tokens"], "output": llm.stats["output_tokens"]}}


# ------------------------------------------------------------------ експертна оценка
def score_expert(path: Path) -> dict:
    by = {}
    with open(path, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            v = r.get("expert_correct(1/0)", "").strip()
            if v in ("0", "1"):
                d = by.setdefault(r["config"], {"rated": 0, "correct": 0, "auto_flagged_but_correct": 0,
                                                "auto_ok_but_wrong": 0})
                d["rated"] += 1
                d["correct"] += int(v)
                flagged = r["auto_status"] != STATUS_OK
                d["auto_flagged_but_correct"] += int(flagged and v == "1")
                d["auto_ok_but_wrong"] += int((not flagged) and v == "0")
    for d in by.values():
        d["expert_accuracy"] = round(d["correct"] / d["rated"], 3) if d["rated"] else None
    return by


# ------------------------------------------------------------------ markdown таблици
def md_verifier(res: dict) -> str:
    lines = [f"### Експеримент 1 – откриване на грешен ключ ({res['n_cases']} случая, модел `{res['model']}`)", "",
             "| Конфигурация | TP | FP | FN | TN | Precision | Recall | F1 | False-alarm |", "|---|---|---|---|---|---|---|---|---|"]
    for k, s in res["summary"].items():
        lines.append(f"| {k} | {s['TP']} | {s['FP']} | {s['FN']} | {s['TN']} | {s['precision']} | {s['recall']} | "
                     f"{s['F1']} | {s['false_alarm_rate']} |")
    lines += ["", f"Средно време за сляпо решаване: {res['avg_seconds_blind']} s/въпрос.", "",
              "Пропуснати грешни ключове (FN) и фалшиви аларми (FP) – кандидати за анализ на грешки:", ""]
    for r in res["rows"]:
        miss = r["is_wrong_key"] and not (r["blind_flag"] or r["numeric_flag"])
        fa = (not r["is_wrong_key"]) and (r["blind_flag"] or r["numeric_flag"])
        if miss or fa:
            lines.append(f"- `{r['case']}`: {'ПРОПУСНАТ' if miss else 'ФАЛШИВА АЛАРМА'}; решение на модела: "
                         f"{r['blind_solver_index']}; {r['blind_reasoning'][:160]}")
    return "\n".join(lines)


def md_generation(res: dict) -> str:
    a = res["aggregate"]
    lines = [f"### Експеримент 2 – генериране на тестове (12 теми × {res['n_per_topic']} въпроса, модел `{res['model']}`)", "",
             "| Конфигурация | Валидна схема | Потвърдени от верификатора | Маркирани (спорни/невалидни) | Ср. време, s | Ср. LLM извиквания |",
             "|---|---|---|---|---|---|"]
    names = {"baseline": "Базов (един промпт, без проверка)", "pipeline_first_pass": "Pipeline – първи проход",
             "pipeline_final": "Pipeline – след поправка"}
    for k in ("baseline", "pipeline_first_pass", "pipeline_final"):
        s = a[k]
        lines.append(f"| {names[k]} | {s['schema_valid_rate']} | {s['verified_rate']} | {s['flagged_rate']} | "
                     f"{s.get('avg_seconds', '–')} | {s.get('avg_llm_calls', '–')} |")
    lines += ["", "Важно: 'Потвърдени' е мярка на автоматичния верификатор, а не доказателство за истинност. "
              "Истинската коректност се определя от експертната оценка (expert_rating.csv)."]
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["verifier", "generation", "all", "score-expert"])
    ap.add_argument("file", nargs="?")
    ap.add_argument("--n", type=int, default=5, help="въпроса на тема (generation)")
    ap.add_argument("--provider")
    ap.add_argument("--model")
    a = ap.parse_args()
    RESULTS.mkdir(parents=True, exist_ok=True)

    if a.cmd == "score-expert":
        res = score_expert(Path(a.file or RESULTS / "expert_rating.csv"))
        print(json.dumps(res, ensure_ascii=False, indent=2))
        (RESULTS / "expert_scores.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        return

    llm = LLMClient(a.provider, a.model, temperature=0.4)
    if llm.is_mock:
        print("ВНИМАНИЕ: mock режим – резултатите са само за smoke тест, НЕ за доклада.", file=sys.stderr)
    md = []
    if a.cmd in ("verifier", "all"):
        print("Експеримент 1: верификатор…", file=sys.stderr)
        r1 = run_verifier(llm)
        (RESULTS / "verifier_results.json").write_text(json.dumps(r1, ensure_ascii=False, indent=2), encoding="utf-8")
        md.append(md_verifier(r1))
    if a.cmd in ("generation", "all"):
        print("Експеримент 2: генериране…", file=sys.stderr)
        r2 = run_generation(llm, a.n)
        (RESULTS / "generation_results.json").write_text(json.dumps(r2, ensure_ascii=False, indent=2), encoding="utf-8")
        md.append(md_generation(r2))
    banner = "> ⚠️ MOCK режим – само smoke тест\n\n" if llm.is_mock else ""
    (RESULTS / "results_tables.md").write_text(banner + "\n\n".join(md), encoding="utf-8")
    print(banner + "\n\n".join(md))


if __name__ == "__main__":
    main()
