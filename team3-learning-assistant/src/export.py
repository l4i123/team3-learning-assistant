"""Експорт на тестове и упражнения (Markdown и печатаем HTML)."""
from __future__ import annotations

import html

BADGE = {"verified": "✅", "disputed": "⚠️", "invalid": "❌", "unchecked": "❔"}


def test_to_markdown(test: dict, with_key: bool = False, with_status: bool = False) -> str:
    out = [f"# {test.get('title', 'Тест')}", ""]
    for q in test["questions"]:
        badge = f" {BADGE.get(q.get('verification', {}).get('status', ''), '')}" if with_status else ""
        out.append(f"**{q['id']}. {q['question']}**{badge}")
        out.append("")
        if q.get("type", "mcq") == "mcq":
            out += [f"- {'ABCD'[i]}) {o}" for i, o in enumerate(q["options"])]
        else:
            out.append("_(отворен въпрос — запишете отговора си)_")
        out.append("")
    if with_key:
        out += ["---", "", "## Ключ с отговори", ""]
        for q in test["questions"]:
            if q.get("type", "mcq") == "mcq":
                out.append(f"{q['id']}. **{'ABCD'[q['correct_index']]}** — {q.get('explanation', '')}")
            else:
                rub = "; ".join(q.get("rubric", []))
                out.append(f"{q['id']}. {q.get('model_answer', '')}  _Критерии: {rub}_")
    return "\n".join(out)


def exercises_to_markdown(items: list[dict], with_solutions: bool = True) -> str:
    out = ["# Упражнения", ""]
    for ex in items:
        out += [f"## Задача {ex['id']} ({ex.get('difficulty', '')})", ex.get("statement", ""), ""]
        if ex.get("hints"):
            out += ["_Подсказки:_"] + [f"- {h}" for h in ex["hints"]] + [""]
        if with_solutions:
            out += ["**Решение:**"] + [f"{i}. {s}" for i, s in enumerate(ex.get("solution_steps", []), 1)]
            out += ["", f"**Отговор:** {ex.get('final_answer', '')}", ""]
    return "\n".join(out)


def markdown_to_html(md: str, title: str = "Материал") -> str:
    """Много прост рендер за печат (без външни библиотеки)."""
    body = []
    for line in md.splitlines():
        e = html.escape(line)
        if line.startswith("# "):
            body.append(f"<h1>{html.escape(line[2:])}</h1>")
        elif line.startswith("## "):
            body.append(f"<h2>{html.escape(line[3:])}</h2>")
        elif line.startswith("- "):
            body.append(f"<li>{html.escape(line[2:])}</li>")
        elif line.strip() == "---":
            body.append("<hr>")
        elif line.strip():
            e = e.replace("**", "\u0000")
            parts = e.split("\u0000")
            e = "".join(f"<b>{p}</b>" if i % 2 else p for i, p in enumerate(parts))
            body.append(f"<p>{e}</p>")
    return (f"<!doctype html><html lang='bg'><meta charset='utf-8'><title>{html.escape(title)}</title>"
            "<style>body{font-family:Arial,sans-serif;max-width:800px;margin:2em auto;line-height:1.5}"
            "li{list-style:none;margin-left:1em}</style><body>" + "\n".join(body) + "</body></html>")
