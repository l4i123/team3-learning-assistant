"""Всички промптове на системата на едно място (лесно за описание в доклада)."""

LANG_NAMES = {"bg": "Bulgarian", "en": "English"}

SYSTEM_AUTHOR = (
    "You are an expert engineering educator and exam author. You write accurate, unambiguous, "
    "pedagogically sound learning material. Never invent facts. If unsure about a fact, choose a different "
    "question. Return ONLY valid JSON, with no markdown fences and no commentary."
)

SYSTEM_SOLVER = (
    "You are a careful engineering student solving a question on your own. Work out the answer yourself "
    "from first principles. Return ONLY valid JSON."
)

SYSTEM_JUDGE = (
    "You are a strict engineering examiner who checks learning material for factual and logical errors. "
    "Return ONLY valid JSON."
)

PROFILE_BLOCK = """Learner profile:
- Level: {level}
- Goal: {goal}
- Weak subtopics to emphasise (may be empty): {weak}
"""

REFERENCE_BLOCK = """Reference material (base the content ONLY on it; do not add facts that are not supported by it):
<<<
{reference}
>>>
"""

TEST_PROMPT = """Create a test on the engineering topic: "{topic}".
{profile}
{reference}
Language of all learner-facing text: {language}.
N_MCQ: {n_mcq}
N_OPEN: {n_open}

Rules for multiple-choice questions (type "mcq"):
- exactly 4 options, exactly one correct; distractors must be plausible (typical student mistakes);
- options WITHOUT letter prefixes ("A)", "1." etc.); do not use "all of the above" / "none of the above";
- "correct_index" is the 0-based index of the correct option;
- "explanation": short worked solution / justification (2-4 sentences);
- if answering needs a numeric calculation, "calc_expr" must be ONE Python arithmetic expression
  (numbers, + - * / **, parentheses, sqrt, pi, sin, cos, tan, log, log10, exp) that evaluates to the number
  shown in the CORRECT option, expressed in the SAME unit as written in that option. Otherwise use null.
- vary the difficulty ("easy" | "medium" | "hard") and cover different subtopics.

Rules for open questions (type "open"): include "model_answer" (concise, correct) and "rubric"
(list of 2-4 checkable points).

Return JSON exactly in this shape:
{{"title": "...", "questions": [
  {{"id": 1, "type": "mcq", "subtopic": "...", "difficulty": "easy", "question": "...",
    "options": ["...", "...", "...", "..."], "correct_index": 0, "explanation": "...", "calc_expr": null}},
  {{"id": 2, "type": "open", "subtopic": "...", "difficulty": "medium", "question": "...",
    "model_answer": "...", "rubric": ["...", "..."]}}
]}}"""

BASELINE_PROMPT = """Generate {n} multiple choice questions with an answer key about "{topic}" for engineering students.
Write in {language}. N_MCQ: {n}
Return JSON: {{"questions": [{{"question": "...", "options": ["...", "...", "...", "..."], "correct_index": 0}}]}}"""

ONE_QUESTION_PROMPT = """Write ONE NEW multiple-choice question (type "mcq") about "{topic}", subtopic "{subtopic}",
difficulty "{difficulty}". It must differ from this rejected question, which was found to be flawed:
{bad}
{reference}
Language: {language}. Follow the same rules as before (4 options, one correct, correct_index 0-based,
explanation, calc_expr or null). Return a single JSON object with the keys:
id, type, subtopic, difficulty, question, options, correct_index, explanation, calc_expr."""

EXPLANATION_PROMPT = """Write a clear explanation of the engineering topic: "{topic}".
{profile}
{reference}
Language: {language}. Adapt depth to the learner level.
Return JSON:
{{"title": "...", "summary": "2-3 sentences",
  "sections": [{{"heading": "...", "body": "markdown text"}}],
  "key_formulas": [{{"name": "...", "formula": "...", "meaning": "..."}}],
  "common_mistakes": ["..."], "self_check": ["question for the learner", "..."]}}"""

EXERCISES_PROMPT = """Create practice exercises on: "{topic}".
{profile}
{reference}
Language: {language}. N_EXERCISES: {n}
Each exercise is a problem with a worked solution; prefer numeric problems with a single final answer.
"calc_expr": ONE Python arithmetic expression that evaluates to the numeric value of the final answer
in the unit written in "final_answer" (or null if not numeric).
Return JSON:
{{"exercises": [{{"id": 1, "difficulty": "easy|medium|hard", "subtopic": "...", "statement": "...",
  "hints": ["..."], "solution_steps": ["..."], "final_answer": "...", "calc_expr": null}}]}}"""

SOLVE_PROMPT = """Solve the following multiple-choice question yourself. You are NOT given the answer key.
{reference}
QUESTION_JSON: {qjson}

Return JSON: {{"reasoning": "brief derivation", "answer": "A|B|C|D", "confidence": 0.0-1.0}}
(A = first option, B = second, C = third, D = fourth.)"""

JUDGE_OPEN_PROMPT = """Check this open question with its model answer and rubric for factual or logical errors,
ambiguity, or rubric points that are not supported by the model answer.
{reference}
ITEM_JSON: {qjson}

Return JSON: {{"correct": true|false, "issues": ["short description of each problem"]}}"""

JUDGE_EXERCISE_PROMPT = """Re-derive the solution of this exercise independently and check that the steps and the
final answer are correct.
ITEM_JSON: {qjson}

Return JSON: {{"correct": true|false, "issues": ["short description of each problem"]}}"""

REVIEW_TEXT_PROMPT = """Review the following engineering explanation for factual errors (wrong formulas, wrong units,
wrong claims). List only real errors, not style remarks.
TEXT_JSON: {tjson}

Return JSON: {{"correct": true|false, "issues": ["..."]}}"""
