"""Персонализиран учебен асистент – Streamlit интерфейс.  Стартиране: streamlit run app.py"""
from __future__ import annotations

import json
import os

import streamlit as st

from src.export import BADGE, exercises_to_markdown, markdown_to_html, test_to_markdown
from src.generator import (build_test, explanation_to_markdown, generate_explanation, generate_exercises)
from src.llm import PRESETS, LLMClient, LLMError
from src.profile import LEVELS, load_profile, record_results, save_profile, weak_subtopics

st.set_page_config(page_title="Учебен асистент (ИИ)", page_icon="🎓", layout="wide")

# ------------------------------------------------------------------ странична лента
st.sidebar.title("⚙️ Настройки")
default_provider = os.getenv("LLM_PROVIDER", "mock")
providers = list(PRESETS)
provider = st.sidebar.selectbox("ИИ доставчик", providers, index=providers.index(default_provider)
                                if default_provider in providers else 0)
model = st.sidebar.text_input("Модел", value=os.getenv("LLM_MODEL") or PRESETS[provider]["model"])
key_env = PRESETS[provider]["key_env"]
api_key = ""
if key_env:
    api_key = st.sidebar.text_input(f"API ключ ({key_env})", type="password", value=os.getenv(key_env, ""))
lang = st.sidebar.radio("Език на материалите", ["bg", "en"], format_func=lambda x: {"bg": "Български", "en": "English"}[x])
verify = st.sidebar.checkbox("Автоматична проверка на коректността", value=True)
max_repairs = st.sidebar.slider("Опити за поправка на спорен въпрос", 0, 2, 1)

if provider == "mock":
    st.sidebar.warning("MOCK режим: няма реален ИИ, съдържанието е демонстрационно.")

profile = load_profile()
st.sidebar.divider()
st.sidebar.subheader("👤 Профил")
profile["name"] = st.sidebar.text_input("Име", profile["name"])
profile["level"] = st.sidebar.selectbox("Ниво", list(LEVELS), index=list(LEVELS).index(profile["level"]),
                                        format_func=LEVELS.get)
profile["goal"] = st.sidebar.text_input("Цел", profile["goal"])
if st.sidebar.button("Запази профила"):
    save_profile(profile)
    st.sidebar.success("Запазено")


def get_llm() -> LLMClient | None:
    try:
        return LLMClient(provider=provider, model=model, api_key=api_key or None)
    except (LLMError, ValueError) as e:
        st.error(str(e))
        return None


# ------------------------------------------------------------------ главна част
st.title("🎓 Персонализиран учебен асистент по инженерни дисциплини")
st.caption("Генерира обяснения, упражнения и тестове с ключ и проверява фактическата им коректност.")

topic = st.text_input("Инженерна тема", value="Закон на Ом и електрически вериги")
reference = st.text_area("Незадължително: учебен текст-източник (ако е зададен, съдържанието се ограничава до него)",
                         height=100)

tab_exp, tab_ex, tab_test, tab_prof = st.tabs(["📖 Обяснение", "✏️ Упражнения", "📝 Тест", "📈 Напредък"])

# ------------------------------------------------------------------ обяснение
with tab_exp:
    if st.button("Генерирай обяснение"):
        llm = get_llm()
        if llm:
            with st.spinner("Генериране…"):
                try:
                    st.session_state["explanation"] = generate_explanation(llm, topic, profile, reference, lang, verify)
                except LLMError as e:
                    st.error(f"Грешка: {e}")
    e = st.session_state.get("explanation")
    if e:
        st.markdown(explanation_to_markdown(e))
        rv = e.get("review")
        if rv:
            if rv["ok"]:
                st.success("Автоматичният преглед не откри фактически грешки (не е гаранция!).")
            elif rv["ok"] is False:
                st.warning("Възможни проблеми:\n\n" + "\n".join(f"- {i}" for i in rv["issues"]))
        st.download_button("⬇️ Markdown", explanation_to_markdown(e), "obyasnenie.md")

# ------------------------------------------------------------------ упражнения
with tab_ex:
    n_ex = st.slider("Брой упражнения", 1, 8, 3)
    if st.button("Генерирай упражнения"):
        llm = get_llm()
        if llm:
            with st.spinner("Генериране…"):
                try:
                    st.session_state["exercises"] = generate_exercises(llm, topic, profile, n_ex, reference, lang, verify)
                except LLMError as err:
                    st.error(f"Грешка: {err}")
    items = st.session_state.get("exercises")
    if items:
        for ex in items:
            v = ex.get("verification", {})
            with st.expander(f"{BADGE.get(v.get('status', ''), '')} Задача {ex['id']} ({ex.get('difficulty', '')})",
                             expanded=True):
                st.markdown(ex.get("statement", ""))
                for h in ex.get("hints", []):
                    st.caption(f"💡 {h}")
                with st.expander("Покажи решението"):
                    for i, s in enumerate(ex.get("solution_steps", []), 1):
                        st.markdown(f"{i}. {s}")
                    st.markdown(f"**Отговор:** {ex.get('final_answer', '')}")
                if v.get("reasons"):
                    st.warning("; ".join(v["reasons"]))
        st.download_button("⬇️ Markdown", exercises_to_markdown(items), "uprazhneniya.md")

# ------------------------------------------------------------------ тест
with tab_test:
    c1, c2 = st.columns(2)
    n_mcq = c1.slider("Въпроси с избираем отговор", 1, 15, 5)
    n_open = c2.slider("Отворени въпроси", 0, 5, 0)
    weak = weak_subtopics(profile, topic)
    if weak:
        st.info("Персонализация: ще бъде поставен акцент върху слабите подтеми – " + ", ".join(weak))
    if st.button("Генерирай и провери тест"):
        llm = get_llm()
        if llm:
            status = st.empty()
            try:
                test = build_test(llm, topic, profile, n_mcq, n_open, reference, lang, verify, max_repairs,
                                  progress=lambda m: status.info(m))
                st.session_state["test"] = test
                st.session_state.pop("graded", None)
                status.empty()
            except LLMError as err:
                status.error(f"Грешка: {err}")
    test = st.session_state.get("test")
    if test:
        s = test.get("summary", {})
        st.markdown(f"**{test['title']}** — ✅ {s.get('verified', 0)} потвърдени · ⚠️ {s.get('disputed', 0)} спорни · "
                    f"❌ {s.get('invalid', 0)} невалидни · ❔ {s.get('unchecked', 0)} непроверени · "
                    f"{test.get('llm_calls')} LLM извиквания · {test.get('seconds')} s")
        with st.form("quiz"):
            for q in test["questions"]:
                v = q.get("verification", {})
                st.markdown(f"**{q['id']}. {q['question']}** {BADGE.get(v.get('status', ''), '')}")
                if q.get("type", "mcq") == "mcq":
                    st.radio("Отговор", range(len(q["options"])), index=None, key=f"ans_{q['id']}",
                             format_func=lambda i, q=q: f"{'ABCD'[i]}) {q['options'][i]}", label_visibility="collapsed")
                else:
                    st.text_area("Вашият отговор", key=f"ans_{q['id']}")
                if v.get("reasons"):
                    st.caption("⚠️ " + "; ".join(v["reasons"]))
            submitted = st.form_submit_button("Предай и оцени")
        if submitted:
            results, score, total = [], 0, 0
            for q in test["questions"]:
                if q.get("type", "mcq") != "mcq":
                    continue
                total += 1
                ok = st.session_state.get(f"ans_{q['id']}") == q["correct_index"]
                score += int(ok)
                results.append((q.get("subtopic", ""), ok))
            record_results(profile, test["topic"], results)
            save_profile(profile)
            st.session_state["graded"] = (score, total)
        if "graded" in st.session_state:
            sc, tot = st.session_state["graded"]
            st.success(f"Резултат: {sc} / {tot}")
            for q in test["questions"]:
                if q.get("type", "mcq") == "mcq":
                    mine = st.session_state.get(f"ans_{q['id']}")
                    mark = "✅" if mine == q["correct_index"] else "❌"
                    st.markdown(f"{mark} **{q['id']}.** верен отговор: **{'ABCD'[q['correct_index']]}** — {q.get('explanation', '')}")
                else:
                    st.markdown(f"📝 **{q['id']}.** Примерен отговор: {q.get('model_answer', '')}  \nКритерии: " +
                                "; ".join(q.get("rubric", [])))
        st.divider()
        d1, d2, d3, d4 = st.columns(4)
        d1.download_button("⬇️ Тест (студент)", test_to_markdown(test), "test_student.md")
        d2.download_button("⬇️ Тест + ключ", test_to_markdown(test, with_key=True, with_status=True), "test_kluch.md")
        d3.download_button("⬇️ Печатаем HTML", markdown_to_html(test_to_markdown(test, with_key=True), test["title"]),
                           "test.html")
        d4.download_button("⬇️ JSON", json.dumps(test, ensure_ascii=False, indent=2), "test.json")

# ------------------------------------------------------------------ напредък
with tab_prof:
    stats = profile.get("stats", {})
    if not stats:
        st.info("Все още няма данни. Решете тест, за да се изгради профил на силните и слабите теми.")
    for t, subs in stats.items():
        st.subheader(t)
        rows = [{"Подтема": k, "Въпроси": v["asked"], "Верни": v["correct"],
                 "Успеваемост %": round(100 * v["correct"] / v["asked"])} for k, v in subs.items()]
        st.dataframe(rows, use_container_width=True, hide_index=True)
    if stats and st.button("Изчисти историята"):
        profile["stats"] = {}
        save_profile(profile)
        st.rerun()
