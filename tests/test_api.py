"""Fluxos completos contra um PostgreSQL real, num banco lingue_test separado."""
import json
import os
import sys
from pathlib import Path

import psycopg
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app import config  # noqa: E402

BASE = config.DATABASE_URL.rsplit("/", 1)[0]
DB = f"lingue_test_{os.getpid()}"
TOKEN = "t" * 32


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    from fastapi.testclient import TestClient
    from app.main import app
    with psycopg.connect(config.DATABASE_URL, autocommit=True) as c:
        c.execute(f"CREATE DATABASE {DB}")
    config.DATABASE_URL, config.API_TOKEN = f"{BASE}/{DB}", TOKEN
    config.MEDIA_DIR = tmp_path_factory.mktemp("media")
    try:
        with TestClient(app, headers={"Authorization": f"Bearer {TOKEN}"}) as t:
            backup = ROOT / "espanhol-backup.json"
            if backup.is_file():
                ok(t.post("/api/v1/import/legacy", json={"data": json.loads(backup.read_text())}))
            for lang in ("es", "en"):
                ok(t.post("/api/v1/activities/import", json=json.loads((ROOT / f"data/seeds/{lang}.json").read_text())))
            yield t
    finally:
        with psycopg.connect(f"{BASE}/lingue", autocommit=True) as c:
            c.execute(f"DROP DATABASE IF EXISTS {DB} WITH (FORCE)")


def ok(r):
    assert r.status_code == 200, r.text
    return r.json()


def first(t, type_, lang="es", n=0):
    return ok(t.get("/api/v1/activities", params={"language": lang, "type": type_}))["items"][n]


def answer(t, a, **kw):
    return t.post("/api/v1/attempts", json={"activity_id": a["id"], "duration_ms": 1000, **kw})


def test_auth(client):
    for h in ({"Authorization": ""}, {"Authorization": "Bearer errado"}):
        for path in ("/stats?language=es", "/ai/context?language=es", "/media/1"):
            assert client.get(f"/api/v1{path}", headers=h).status_code == 401
    page = client.get("/", headers={"Authorization": ""})
    assert page.status_code == 200 and TOKEN not in page.text and "postgres" not in page.text


def test_import_is_idempotent_and_atomic(client):
    seed = json.loads((ROOT / "data/seeds/en.json").read_text())
    again = ok(client.post("/api/v1/activities/import", json=seed))
    assert again["created"] == again["updated"] == 0
    good = {"external_id": "novo-1", "type": "cloze", "concepts": ["x"], "prompt": "a ___", "payload": {"accepted_answers": ["b"]}}
    doc = {"schema_version": 1, "language": "es", "source": "t", "activities": [good, {**good, "external_id": "novo-2", "prompt": "sem"}]}
    r = client.post("/api/v1/activities/import", json=doc)
    assert r.status_code == 422 and "activities.1" in r.json()["issues"][0]["path"]
    total = lambda: ok(client.get("/api/v1/activities", params={"language": "es"}))["total"]  # noqa: E731
    before = total()
    doc["activities"] = [good]
    assert ok(client.post("/api/v1/activities/import?dry_run=true", json=doc))["created"] == 1
    assert total() == before
    r = ok(client.post("/api/v1/activities/import", json=doc))
    assert r["created"] == 1 and r["warnings"] and total() == before + 1
    good["payload"] = {"accepted_answers": ["c"]}
    assert ok(client.post("/api/v1/activities/import", json=doc))["updated"] == 1
    good["type"], good["payload"] = "diary", {}
    assert client.post("/api/v1/activities/import", json=doc).status_code == 409


def test_every_type_can_be_answered(client):
    for lang in ("es", "en"):
        for t in ok(client.get("/api/v1/activities/types", params={"language": lang})):
            a = first(client, t["type"], lang)
            p, body = a["payload"], {"response": {}}
            if t["type"] == "matching":
                body["response"] = {"pairs": {x["left"]: x["right"] for x in p["pairs"]}}
            elif t["type"] == "listening_comprehension":
                body["response"] = {"answers": [q["answer"] for q in p["questions"]]}
            elif t["grading"] in ("exact", "soft"):
                body["response"] = {"text": p.get("answer") or p["accepted_answers"][0]}
            elif t["grading"] == "rating":
                body["self_rating"] = 3
            else:
                body = {"response": {"text": "Un texto."}, "self_rating": 3}
            r = ok(answer(client, a, **body))
            assert r["saved"] and r["correct"] is True, t["type"]


def test_wrong_answer_records_error(client):
    a = first(client, "cloze", "en")
    r = ok(answer(client, a, response={"text": "zzz"}))
    assert r["correct"] is False and r["review"]["stage"] == 0
    errs = ok(client.get("/api/v1/errors", params={"language": "en"}))
    assert errs[0]["original"] == "zzz" and errs[0]["concept"]


def test_soft_answer_waits_for_self_rating(client):
    a = first(client, "written_translation")
    r = ok(answer(client, a, response={"text": "Otra forma distinta"}))
    assert r["needs_self_rating"] and not r["saved"]
    r = ok(answer(client, a, response={"text": "Otra forma distinta"}, self_rating=3))
    assert r["saved"] and r["evaluation"] == "self" and r["submission_id"]
    assert answer(client, first(client, "flashcard"), response={}).status_code == 422
    assert answer(client, first(client, "diary"), response={"text": " "}, self_rating=3).status_code == 422


def test_session(client):
    s = ok(client.post("/api/v1/sessions", json={"language": "es", "size": 10}))
    assert len(s["items"]) == 10 and len({i["type"] for i in s["items"]}) >= 5
    outside = first(client, "external_conversation")
    assert answer(client, outside, session_id=s["id"], self_rating=3).status_code == 422
    ok(answer(client, s["items"][0], session_id=s["id"], response={"text": "x"}, self_rating=2))
    assert ok(client.post(f"/api/v1/sessions/{s['id']}/finish"))["attempts"] == 1
    assert client.post("/api/v1/sessions", json={"language": "fr"}).status_code == 404


def fix(original, correction, sentence, key="olvidar_olvidarse"):
    return {"original": original, "correction": correction, "explanation": "Primeira pessoa.", "category": "conjugation",
            "corrected_sentence": sentence, "translation": "Eu esqueci a frase.", "concept": {"key": key, "term": "olvidar"}}


def test_writing_to_correction_to_exercises(client):
    a = first(client, "diary")
    sub = ok(answer(client, a, response={"text": "Yo olvidó la frase y fui bien."}))
    assert sub["evaluation"] == "pending_ai" and sub["correct"] is None
    rep = ok(client.post("/api/v1/conversations/reports", json={"language": "es", "topic": "viajes", "report": "Relatório\n  original"}))
    ctx = ok(client.get("/api/v1/ai/context", params={"language": "es"}))
    assert sub["submission_id"] in [s["id"] for s in ctx["pending_submissions"]]
    assert ctx["pending_reports"][0]["report"] == "Relatório\n  original"
    assert TOKEN not in json.dumps(ctx)

    result = {"schema_version": 1, "language": "es", "source": "claude", "diagnosis": "Revisar pretérito.", "evaluations": [
        {"source": "submission", "id": sub["submission_id"], "corrected_text": "Yo olvidé la frase y me fue bien.", "score": 70,
         "errors": [fix("Yo olvidó la frase", "olvidé", "Yo olvidé la frase."), fix("fui bien", "me fue bien", "Me fue bien.", "irle_bien")]},
        {"source": "report", "id": rep["id"], "errors": []}]}
    assert ok(client.post("/api/v1/ai/results?dry_run=true", json=result))["errors_proposed"] == 2
    assert ok(client.post("/api/v1/ai/results", json=result))["errors_proposed"] == 2
    assert client.post("/api/v1/ai/results", json=result).status_code == 409

    item = next(s for s in ok(client.get("/api/v1/submissions", params={"language": "es"})) if s["id"] == sub["submission_id"])
    assert item["status"] == "evaluated" and item["text"].startswith("Yo olvidó") and len(item["errors"]) == 2
    e1, e2 = item["errors"]
    r = ok(client.post(f"/api/v1/errors/{e1['id']}/decision", json={"accept": True}))
    assert r["activities"] >= 4
    cards = ok(client.get("/api/v1/activities", params={"language": "es", "type": "flashcard", "limit": 200}))["items"]
    assert sum(c["concepts"][0]["key"] == "olvidar_olvidarse" for c in cards) == 1
    assert ok(client.post(f"/api/v1/errors/{e2['id']}/decision", json={"accept": False}))["activities"] == 0
    assert client.post(f"/api/v1/errors/{e1['id']}/decision", json={"accept": True}).status_code == 409
    assert ok(client.get("/api/v1/ai/diagnosis", params={"language": "es"}))["diagnosis"] == "Revisar pretérito."
    assert "Yo olvidó la frase" in ok(client.post("/api/v1/conversations/prompt", json={"language": "es", "topic": "viajes"}))["prompt"]


def test_ai_result_is_atomic(client):
    bad = {"schema_version": 1, "language": "es", "diagnosis": "x", "evaluations": [{"source": "submission", "id": 999999}],
           "vocabulary": [{"term": "fantasma", "translation": "x"}]}
    assert client.post("/api/v1/ai/results", json=bad).status_code == 422
    assert not ok(client.get("/api/v1/concepts", params={"language": "es", "search": "fantasma"}))


def test_vocabulary_csv_media_settings(client):
    r = ok(client.post("/api/v1/vocabulary/csv", json={"language": "en", "csv": "term;translation;example;example_translation\nyet;ainda;I am not ready yet.;Ainda não estou pronto."}))
    assert r["created"] == 4
    assert "yet" in ok(client.get("/api/v1/vocabulary/csv", params={"language": "en"}))["csv"]
    assert client.post("/api/v1/vocabulary/csv", json={"language": "en", "csv": "a,b\n1,2"}).status_code == 422
    m = ok(client.post("/api/v1/media", files={"file": ("a", b"abc", "audio/webm;codecs=opus")}))
    got = client.get(f"/api/v1/media/{m['id']}")
    assert got.content == b"abc" and got.headers["content-type"].startswith("audio/webm")
    assert client.post("/api/v1/media", files={"file": ("a.html", b"<script>", "text/html")}).status_code == 415
    r = ok(answer(client, first(client, "monologue"), media_id=m["id"], self_rating=4))
    assert r["submission_id"]
    assert ok(client.patch("/api/v1/settings", json={"session_size": 5}))["session_size"] == 5
    assert client.patch("/api/v1/settings", json={"intervals_days": [3, 1]}).status_code == 422
    ok(client.put("/api/v1/languages/fr", json={"name": "Francês", "native_name": "Français", "speech_locale": "fr-FR"}))
    ok(client.post("/api/v1/vocabulary", json={"language": "fr", "items": [{"term": "bonjour", "translation": "olá"}]}))
    assert ok(client.post("/api/v1/sessions", json={"language": "fr"}))["items"]


def test_stats_and_contract(client):
    s = ok(client.get("/api/v1/stats", params={"language": "es", "days": 7}))
    assert len(s["daily"]) == 7 and s["streak_days"] == 1 and s["totals"]["attempts"] > 20
    assert {"deterministic", "self", "pending_ai"} <= {r["evaluation"] for r in s["by_type"]}
    c = ok(client.get("/api/v1/ai/contract", params={"language": "es"}))
    assert len(c["activity_types"]) == 25
    assert "study_data" in ok(client.get("/api/v1/ai/prompt", params={"language": "es"}))["prompt"]
