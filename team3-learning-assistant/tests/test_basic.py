import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.generator import build_test, shuffle_options  # noqa: E402
from src.llm import LLMClient, extract_json  # noqa: E402
from src.profile import default_profile, record_results, weak_subtopics  # noqa: E402
from src.safe_eval import close, first_number, safe_eval  # noqa: E402
from src.verifier import check_structure, numeric_check  # noqa: E402


def test_safe_eval_ok():
    assert safe_eval("1/(1/100+1/100)") == pytest.approx(50)
    assert safe_eval("sqrt(16)+2**3") == 12
    assert safe_eval("0,5*2") == 1.0


@pytest.mark.parametrize("bad", ["__import__('os').system('ls')", "open('x')", "2**1000", "a+1", "[1]"])
def test_safe_eval_rejects(bad):
    with pytest.raises(Exception):
        safe_eval(bad)


def test_first_number():
    assert first_number("3,6 MJ") == 3.6
    assert first_number("12 500 N") == 12500
    assert first_number("30 %") == 30
    assert first_number("без число") is None


def test_close():
    assert close(50, 50.5) and not close(50, 60)


def test_structure():
    ok = {"question": "q", "options": ["a", "b", "c", "d"], "correct_index": 2}
    assert check_structure(ok) == []
    assert check_structure({**ok, "options": ["a", "a", "c", "d"]})
    assert check_structure({**ok, "correct_index": 7})
    assert check_structure({**ok, "options": ["a", "b"]})


def test_numeric_check_detects_wrong_key():
    q = {"question": "q", "options": ["1 A", "3 A", "8 A", "9 A"], "correct_index": 1, "calc_expr": "12/4"}
    assert numeric_check(q)["ok"] is True
    q["correct_index"] = 2
    assert numeric_check(q)["ok"] is False


def test_shuffle_keeps_correct_answer():
    import random
    q = {"type": "mcq", "question": "q", "options": ["a", "b", "c", "d"], "correct_index": 1}
    shuffle_options(q, random.Random(1))
    assert q["options"][q["correct_index"]] == "b"


def test_extract_json_fenced():
    assert extract_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert extract_json('Ето: {"a": [1,2]} край') == {"a": [1, 2]}


def test_profile_weak_topics():
    p = default_profile()
    record_results(p, "T", [("x", False), ("x", False), ("y", True)])
    assert weak_subtopics(p, "T") == ["x"]


def test_pipeline_mock_end_to_end():
    llm = LLMClient("mock")
    t = build_test(llm, "Тема", default_profile(), n_mcq=4, n_open=1)
    assert len(t["questions"]) == 5
    assert t["summary"]["verified"] >= 4
    for q in t["questions"]:
        if q["type"] == "mcq":
            assert check_structure(q) == []
