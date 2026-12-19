"""Команден интерфейс (без Streamlit).

Примери:
  python cli.py test --topic "Закон на Ом" --n 5 --out test.md
  python cli.py explain --topic "Закон на Ом"
  python cli.py exercises --topic "Закон на Ом" --n 3
"""
from __future__ import annotations

import argparse
import json
import sys

from src.export import exercises_to_markdown, test_to_markdown
from src.generator import build_test, explanation_to_markdown, generate_exercises, generate_explanation
from src.llm import LLMClient
from src.profile import load_profile


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["test", "explain", "exercises"])
    ap.add_argument("--topic", required=True)
    ap.add_argument("--n", type=int, default=5)
    ap.add_argument("--open", type=int, default=0, help="брой отворени въпроси (за test)")
    ap.add_argument("--lang", default="bg", choices=["bg", "en"])
    ap.add_argument("--reference", help="път до текстов файл-източник")
    ap.add_argument("--provider")
    ap.add_argument("--model")
    ap.add_argument("--out", help="файл за изход (по подразбиране stdout)")
    ap.add_argument("--json", action="store_true", help="изход в JSON")
    a = ap.parse_args()

    llm = LLMClient(a.provider, a.model)
    profile = load_profile()
    ref = open(a.reference, encoding="utf-8").read() if a.reference else None
    if a.cmd == "test":
        res = build_test(llm, a.topic, profile, a.n, a.open, ref, a.lang, progress=lambda m: print(m, file=sys.stderr))
        text = json.dumps(res, ensure_ascii=False, indent=2) if a.json else test_to_markdown(res, True, True)
    elif a.cmd == "explain":
        res = generate_explanation(llm, a.topic, profile, ref, a.lang)
        text = json.dumps(res, ensure_ascii=False, indent=2) if a.json else explanation_to_markdown(res)
    else:
        res = generate_exercises(llm, a.topic, profile, a.n, ref, a.lang)
        text = json.dumps(res, ensure_ascii=False, indent=2) if a.json else exercises_to_markdown(res)
    if a.out:
        open(a.out, "w", encoding="utf-8").write(text)
        print(f"Записано в {a.out}", file=sys.stderr)
    else:
        print(text)


if __name__ == "__main__":
    main()
