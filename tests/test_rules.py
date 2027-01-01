"""Regras puras, sem banco."""
import json
import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from pydantic import ValidationError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.contracts import TYPES, Activity, ActivityDocument, AIResult, VocabularyItem  # noqa: E402
from app.learning import build_session, derive_activities, grade, make_cloze, next_state  # noqa: E402

NOW = datetime(2027, 1, 1, tzinfo=timezone.utc)
DAYS = [1, 3, 7, 15, 30]


def test_grading_accents_and_variants():
    p = {"accepted_answers": ["Yo olvidé la frase."]}
    assert grade("cloze", p, {"text": "  yo OLVIDÉ la frase "})["correct"] is True
    r = grade("cloze", p, {"text": "yo olvide la frase"})
    assert r["correct"] is True and r["accent_only"]
    assert grade("cloze", p, {"text": "yo olvidó la frase"})["correct"] is False
    assert grade("written_translation", p, {"text": "me olvidé"})["correct"] is None
    assert grade("cloze", p, {"text": ""})["correct"] is False


def test_grading_matching_and_listening():
    p = {"pairs": [{"left": "a", "right": "1"}, {"left": "b", "right": "2"}]}
    assert grade("matching", p, {"pairs": {"a": "1", "b": "2"}})["correct"]
    bad = grade("matching", p, {"pairs": {"a": "2", "b": "2"}})
    assert bad["correct"] is False and bad["expected"] == "a = 1"
    q = {"questions": [{"answer": "x"}, {"answer": "y"}]}
    assert grade("listening_comprehension", q, {"answers": ["x"]})["correct"] is False


def test_flashcard_needs_three_in_a_row():
    s = None
    for expected in (1, 2):
        s = next_state(s, True, NOW, DAYS, is_flashcard=True)
        assert (s["stage"], s["streak"]) == (0, expected)
    s = next_state(s, False, NOW, DAYS, is_flashcard=True)
    assert s["streak"] == 0
    for _ in range(3):
        s = next_state(s, True, NOW, DAYS, is_flashcard=True)
    assert s == {"stage": 1, "streak": 0, "due_at": NOW + timedelta(days=1)}


def test_intervals_early_success_and_lapse():
    s, t, gaps = None, NOW, []
    for _ in range(6):
        s = next_state(s, True, t, DAYS)
        gaps.append((s["due_at"] - t).days)
        t = s["due_at"]
    assert gaps == [1, 3, 7, 15, 30, 30]
    assert next_state(s, True, t - timedelta(days=2), DAYS)["stage"] == s["stage"]
    assert next_state(s, False, t, DAYS)["stage"] == 4
    assert next_state(s, False, t, DAYS, very_bad=True)["stage"] == 0


def test_session_mix_and_variety():
    kinds = ["cloze", "dictation", "matching", "word_order", "written_translation", "phonetic_discrimination"]
    rows = []
    for i in range(120):
        writing = i % 12 == 0
        rows.append(dict(id=i, type="guided_writing" if writing else kinds[i % 6], level="application" if writing else "recall",
                         difficulty="intermediate", concept_ids=[i % 30], attempts=int(i % 2), done_today=i == 5,
                         overdue_days=float(i) if i % 3 == 0 else None, trouble=1.0 if i % 5 == 0 else 0.0))
    s = build_session(rows, 12, {"review": 40, "difficulty": 30, "new": 20, "challenge": 10}, random.Random(1))
    assert len(s) == 12 == len({x["id"] for x in s})
    assert 5 not in {x["id"] for x in s}
    assert len({x["type"] for x in s}) >= 5
    assert sum(x["type"] == "guided_writing" for x in s) == 1
    assert all(a["type"] != b["type"] for a, b in zip(s, s[1:]))
    assert build_session([], 12, {"review": 1}, random.Random(1)) == []


def test_cloze_generation():
    assert make_cloze("A menudo leo.", "A menudo") == "___ leo."
    assert make_cloze("Suelo caminar.", "Soler") is None
    assert make_cloze("que sí que no", "que") is None


def test_derived_activities_are_valid():
    item = VocabularyItem(term="still", translation="ainda", examples=[
        {"text": "I still have time.", "translation": "Ainda tenho tempo."}, {"text": "Do you still live here?", "translation": "Você ainda mora aqui?"}])
    made = [Activity(**a) for a in derive_activities("still", item)]
    assert {a.type for a in made} == {"flashcard", "cloze", "written_translation", "dictation", "word_order", "audio_translation"}


@pytest.mark.parametrize("type_,prompt,payload", [
    ("cloze", "sem lacuna", {"accepted_answers": ["x"]}),
    ("cloze", "a ___", {"accepted_answers": ["x"], "options": ["y", "z"]}),
    ("cloze", "a ___", {"accepted_answers": ["x"], "extra": 1}),
    ("word_order", "p", {"tokens": ["a", "b"], "accepted_answers": ["a c"]}),
    ("phonetic_discrimination", "p", {"text": "a", "options": ["a", "b"], "answer": "c"}),
    ("image_writing", "p", {"image": "javascript:alert(1)", "image_alt": "x"}),
])
def test_invalid_payloads(type_, prompt, payload):
    with pytest.raises(ValidationError):
        Activity(external_id="x", type=type_, prompt=prompt, payload=payload)


@pytest.mark.parametrize("lang", ["es", "en"])
def test_seeds_cover_every_type(lang):
    doc = ActivityDocument(**json.loads((ROOT / f"data/seeds/{lang}.json").read_text()))
    assert {a.type for a in doc.activities} | {"flashcard"} == set(TYPES)
    AIResult.model_json_schema()
