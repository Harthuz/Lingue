"""Regras puras de correção, revisão espaçada e montagem da sessão."""

from __future__ import annotations

import random
import re
from collections import Counter
from datetime import datetime, timedelta
from typing import Any

from .contracts import BLANK, VocabularyItem, grading_of, normalize, skill_of

ROUND_STREAK = 3


# ---------- Correção ----------


def match_text(given: str, accepted: list[str]) -> tuple[bool, bool]:
    """(correto, só_acento): acento trocado conta como acerto com aviso."""
    if normalize(given) in {normalize(a) for a in accepted}:
        return True, False
    loose = normalize(given, accents=False)
    if loose and loose in {normalize(a, accents=False) for a in accepted}:
        return True, True
    return False, False


def grade(type_: str, payload: dict[str, Any], response: dict[str, Any]) -> dict[str, Any]:
    """Resultado: correct (None = exige autoavaliação/IA), expected, given, accent_only."""
    text = str(response.get("text") or "").strip()
    out: dict[str, Any] = {"correct": None, "expected": "", "given": text, "accent_only": False}

    if type_ == "matching":
        expected = {p["left"]: p["right"] for p in payload["pairs"]}
        given = response.get("pairs") or {}
        wrong = [k for k, v in expected.items() if given.get(k) != v]
        out.update(
            correct=not wrong,
            expected="; ".join(f"{k} = {expected[k]}" for k in wrong or expected),
            given="; ".join(f"{k} = {given.get(k) or '—'}" for k in wrong or expected),
        )
    elif type_ == "listening_comprehension":
        given_list = response.get("answers") or []
        questions = payload["questions"]
        answers = [given_list[i] if i < len(given_list) else None for i in range(len(questions))]
        wrong_i = [i for i, q in enumerate(questions) if answers[i] != q["answer"]]
        shown = wrong_i or range(len(questions))
        out.update(
            correct=not wrong_i,
            expected="; ".join(questions[i]["answer"] for i in shown),
            given="; ".join(str(answers[i] or "—") for i in shown),
        )
    elif type_ == "phonetic_discrimination":
        out.update(correct=text == payload["answer"], expected=payload["answer"])
    elif grading_of(type_) in ("exact", "soft"):
        ok, accent_only = match_text(text, payload["accepted_answers"])
        out.update(expected=payload["accepted_answers"][0], accent_only=accent_only)
        out["correct"] = True if ok else (False if grading_of(type_) == "exact" else None)
    return out


# ---------- Revisão espaçada ----------


def next_state(
    state: dict[str, Any] | None,
    good: bool,
    now: datetime,
    intervals: list[int],
    *,
    is_flashcard: bool = False,
    very_bad: bool = False,
) -> dict[str, Any]:
    """Avança ou recua um estado de revisão.

    Flashcards só avançam após três avaliações positivas seguidas. Acertar antes do
    vencimento não avança o estágio: repetir no mesmo dia não prova retenção.
    """
    stage = state["stage"] if state else 0
    streak = state["streak"] if state else 0
    due = state["due_at"] if state else now

    if not good:
        return {"stage": 0 if very_bad else max(0, stage - 1), "streak": 0, "due_at": now}
    streak += 1
    if is_flashcard and streak < ROUND_STREAK:
        return {"stage": stage, "streak": streak, "due_at": due}
    if due > now:
        return {"stage": stage, "streak": 0, "due_at": due}
    stage = min(stage + 1, len(intervals))
    return {"stage": stage, "streak": 0, "due_at": now + timedelta(days=intervals[stage - 1])}


# ---------- Sessão diária ----------


def build_session(rows: list[dict[str, Any]], size: int, mix: dict[str, int], rng: random.Random) -> list[dict]:
    """Escolhe atividades por cota (revisão, dificuldade, novo, desafio) alternando modalidades.

    Cada linha traz: id, type, level, difficulty, concept_ids, overdue_days (None = nada vencido),
    trouble (peso de erros), attempts, done_today.
    """
    pool = [r for r in rows if not r["done_today"]]
    rng.shuffle(pool)
    # Produção livre entra só como desafio, para a sessão não virar uma pilha de redações.
    closed = [r for r in pool if r["level"] != "application"]
    buckets = {
        "review": sorted((r for r in closed if r["overdue_days"] is not None), key=lambda r: -r["overdue_days"]),
        "difficulty": sorted((r for r in closed if r["trouble"] > 0), key=lambda r: -r["trouble"]),
        "new": [r for r in closed if r["attempts"] == 0 and r["overdue_days"] is None],
        "challenge": [r for r in pool if r["level"] == "application" or r["difficulty"] == "advanced"],
    }
    total = sum(mix.values()) or 1
    exact = {k: size * mix.get(k, 0) / total for k in buckets}
    quota = {k: int(v) for k, v in exact.items()}
    for k in sorted(exact, key=lambda k: quota[k] - exact[k])[: size - sum(quota.values())]:
        quota[k] += 1

    chosen: list[dict] = []
    used: set[int] = set()
    types: Counter[str] = Counter()
    skills: Counter[str] = Counter()
    seen_concepts: Counter[int] = Counter()

    def take(bucket: list[dict], amount: int, label: str) -> None:
        for _ in range(amount):
            best, best_cost = None, None
            for rank, row in enumerate(bucket):
                if row["id"] in used:
                    continue
                # Repetir modalidade, competência ou conceito custa mais que perder posição na fila.
                cost = (
                    rank / max(len(bucket), 1)
                    + types[row["type"]] * 1.5
                    + skills[skill_of(row["type"])] * 0.4
                    + sum(seen_concepts[c] for c in row["concept_ids"]) * 1.0
                )
                if best_cost is None or cost < best_cost:
                    best, best_cost = row, cost
            if best is None:
                return
            used.add(best["id"])
            types[best["type"]] += 1
            skills[skill_of(best["type"])] += 1
            seen_concepts.update(best["concept_ids"])
            chosen.append({"id": best["id"], "type": best["type"], "reason": label})

    for name in ("review", "difficulty", "new", "challenge"):
        take(buckets[name], quota[name], name)
    take(closed, size - len(chosen), "extra")
    take(pool, size - len(chosen), "extra")

    # Intercala para não repetir a mesma modalidade em sequência; desafio fica no fim.
    challenges = [c for c in chosen if c["reason"] == "challenge"]
    rest = [c for c in chosen if c["reason"] != "challenge"]
    ordered: list[dict] = []
    while rest:
        last = ordered[-1]["type"] if ordered else None
        # A modalidade com mais itens restantes sai primeiro; senão ela sobra acumulada no fim.
        left = Counter(c["type"] for c in rest)
        pick = max(rest, key=lambda c: (c["type"] != last, left[c["type"]]))
        rest.remove(pick)
        ordered.append(pick)
    return ordered + challenges


# ---------- Exercícios derivados ----------


def make_cloze(sentence: str, term: str) -> str | None:
    """Troca a única ocorrência inteira do termo por uma lacuna."""
    found = list(re.finditer(rf"(?<!\w){re.escape(term)}(?!\w)", sentence, re.IGNORECASE))
    if len(found) != 1:
        return None
    return sentence[: found[0].start()] + BLANK + sentence[found[0].end():]


def shuffled_tokens(sentence: str) -> list[str] | None:
    tokens = [t for t in (re.sub(r"^[^\w]+|[^\w]+$", "", w) for w in sentence.split()) if t]
    if not 3 <= len(tokens) <= 12:
        return None
    # Sem a maiúscula inicial, que entregaria a primeira palavra.
    if tokens[0] not in ("I",) and not tokens[0].startswith("I'"):
        tokens[0] = tokens[0][0].lower() + tokens[0][1:]
    original = list(tokens)
    rng = random.Random(sentence)
    for _ in range(10):
        rng.shuffle(tokens)
        if tokens != original:
            return tokens
    return None


def derive_activities(key: str, item: VocabularyItem) -> list[dict[str, Any]]:
    """Flashcard + cloze, tradução, ditado e ordenação a partir dos exemplos."""
    def act(suffix: str, type_: str, prompt: str, payload: dict[str, Any]) -> dict[str, Any]:
        return {
            "external_id": f"{key}.{suffix}", "type": type_, "difficulty": "intermediate",
            "concepts": [key], "prompt": prompt, "payload": payload,
        }

    examples = [e.model_dump() for e in item.examples]
    out = [act("flashcard", "flashcard", "Lembre o significado antes de virar o cartão.", {
        "front": item.term, "back": item.translation, "pronunciation": item.pronunciation,
        "explanation": item.explanation, "examples": examples,
    })]
    for n, ex in enumerate(item.examples, 1):
        gap = make_cloze(ex.text, item.term)
        if gap:
            out.append(act(f"cloze{n}", "cloze", gap, {
                "accepted_answers": [item.term], "translation": ex.translation,
                "explanation": item.explanation or f"{item.term}: {item.translation}",
            }))
        # Alterna as modalidades entre os exemplos para não repetir a mesma frase em todas.
        if n % 2:
            if ex.translation:
                out.append(act(f"translation{n}", "written_translation", "Traduza a frase.", {
                    "sentence": ex.translation, "accepted_answers": [ex.text],
                }))
            out.append(act(f"dictation{n}", "dictation", "Ouça e escreva o que foi dito.", {
                "text": ex.text, "accepted_answers": [ex.text],
                "explanation": ex.translation,
            }))
        else:
            tokens = shuffled_tokens(ex.text)
            if tokens:
                out.append(act(f"order{n}", "word_order", "Monte a frase na ordem correta.", {
                    "tokens": tokens, "accepted_answers": [ex.text], "translation": ex.translation,
                }))
            if ex.translation:
                out.append(act(f"audio{n}", "audio_translation", "Ouça e escreva o significado em português.", {
                    "text": ex.text, "accepted_answers": [ex.translation],
                }))
    return out
