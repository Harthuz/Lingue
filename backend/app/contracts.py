"""Contrato JSON de atividades e de resultados da IA (schema_version 1).

Cada modalidade tem um payload próprio. Campos desconhecidos são rejeitados para
que um erro de digitação da IA apareça na importação, e não no meio do estudo.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError, model_validator

SCHEMA_VERSION = 1
BLANK = "___"

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=8000)]
Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
Key = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120, pattern=r"^[\w.\-]+$")]
Lang = Annotated[str, StringConstraints(pattern=r"^[a-z]{2,3}(-[A-Z]{2})?$")]
Difficulty = Literal["beginner", "intermediate", "advanced"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


def normalize(text: str, accents: bool = True) -> str:
    text = unicodedata.normalize("NFC", text).casefold().replace("’", "'")
    if not accents:
        text = "".join(c for c in unicodedata.normalize("NFD", text) if not unicodedata.combining(c))
    text = re.sub(r"[^\w\s']", " ", text)
    return " ".join(text.split())


def slug(text: str) -> str:
    plain = normalize(text, accents=False).replace("'", "")
    return re.sub(r"\s+", "_", plain)[:110] or "item"


# ---------- Payloads ----------


class Base(Strict):
    explanation: str = ""
    hint: str = ""


class Example(Strict):
    text: Short
    translation: str = ""


class Flashcard(Base):
    front: Short
    back: Short
    pronunciation: str = ""
    examples: list[Example] = []


class Pair(Strict):
    left: Short
    right: Short


class Matching(Base):
    pairs: list[Pair] = Field(min_length=2, max_length=8)

    @model_validator(mode="after")
    def unique(self):
        for side in ("left", "right"):
            values = [normalize(getattr(p, side)) for p in self.pairs]
            if len(set(values)) != len(values):
                raise ValueError(f"os valores de '{side}' não podem se repetir")
        return self


class Answers(Base):
    accepted_answers: list[Short] = Field(min_length=1)


class WithOptions(Answers):
    options: list[Short] = []

    @model_validator(mode="after")
    def answer_in_options(self):
        if self.options:
            if len(self.options) < 2:
                raise ValueError("'options' precisa de ao menos 2 alternativas")
            if not {normalize(a) for a in self.accepted_answers} & {normalize(o) for o in self.options}:
                raise ValueError("nenhuma resposta aceita aparece em 'options'")
        return self


class Cloze(WithOptions):
    translation: str = ""


class WordOrder(Answers):
    tokens: list[Short] = Field(min_length=2)
    translation: str = ""

    @model_validator(mode="after")
    def same_words(self):
        have = Counter(normalize(" ".join(self.tokens)).split())
        for answer in self.accepted_answers:
            if Counter(normalize(answer).split()) != have:
                raise ValueError(f"'tokens' não formam exatamente a frase '{answer}'")
        return self


class ErrorCorrection(Answers):
    sentence: Short


class Transformation(Answers):
    sentence: Short


class WrittenTranslation(Answers):
    sentence: Short


class Writing(Base):
    required_terms: list[Short] = []
    min_words: int = Field(default=30, ge=1, le=1000)


class StoryContinuation(Writing):
    story: Text


class ImageTask(Writing):
    image: Annotated[str, StringConstraints(pattern=r"^(/static/img/[\w.\-]+|https://\S+)$")]
    image_alt: Short


class ReadingSummary(Writing):
    text: Text
    questions: list[Short] = []


class Audio(Answers):
    """`text` é lido por TTS; `audio_media_id` usa um áudio importado no lugar."""

    text: Text
    audio_media_id: int | None = None


class AudioCloze(Audio):
    transcript: Text

    @model_validator(mode="after")
    def blank(self):
        if self.transcript.count(BLANK) != 1:
            raise ValueError(f"'transcript' precisa de exatamente uma lacuna {BLANK}")
        return self


class Question(Strict):
    question: Short
    options: list[Short] = Field(min_length=2, max_length=6)
    answer: Short

    @model_validator(mode="after")
    def valid(self):
        if self.answer not in self.options:
            raise ValueError("'answer' precisa ser idêntica a uma das 'options'")
        return self


class Listening(Base):
    text: Text
    audio_media_id: int | None = None
    questions: list[Question] = Field(min_length=1)


class Phonetic(Base):
    text: Short
    audio_media_id: int | None = None
    options: list[Short] = Field(min_length=2, max_length=6)
    answer: Short

    @model_validator(mode="after")
    def valid(self):
        if self.answer not in self.options:
            raise ValueError("'answer' precisa ser idêntica a uma das 'options'")
        return self


class Progressive(Audio):
    speeds: list[Annotated[float, Field(ge=0.4, le=1.5)]] = Field(default=[0.6, 0.8, 1.0], min_length=2)


class ReadAloud(Base):
    text: Text


class OralTranslation(Base):
    sentence: Short
    reference: Short


class Speaking(Base):
    required_terms: list[Short] = []
    seconds: int = Field(default=60, ge=10, le=600)


class Debate(Speaking):
    counterarguments: list[Short] = Field(min_length=1)


class ImageSpeaking(Speaking):
    image: Annotated[str, StringConstraints(pattern=r"^(/static/img/[\w.\-]+|https://\S+)$")]
    image_alt: Short


class Repetition(Base):
    phrases: list[Short] = Field(min_length=1, max_length=10)


class External(Base):
    topic: Short
    goals: list[Short] = []


# tipo -> (payload, competência, nível de domínio exercitado, correção)
#   exact : correção determinística definitiva
#   soft  : igual a uma resposta aceita = certo; diferente = autoavaliação + IA
#   rating: o usuário avalia o próprio domínio
#   open  : texto ou gravação, avaliação qualitativa posterior
TYPES: dict[str, tuple[type[Base], str, str, str]] = {
    "flashcard": (Flashcard, "vocabulary", "recognition", "rating"),
    "matching": (Matching, "vocabulary", "recognition", "exact"),
    "cloze": (Cloze, "vocabulary", "recall", "exact"),
    "word_order": (WordOrder, "vocabulary", "recall", "exact"),
    "error_correction": (ErrorCorrection, "vocabulary", "recall", "soft"),
    "transformation": (Transformation, "vocabulary", "recall", "soft"),
    "written_translation": (WrittenTranslation, "writing", "recall", "soft"),
    "guided_writing": (Writing, "writing", "application", "open"),
    "diary": (Writing, "writing", "application", "open"),
    "story_continuation": (StoryContinuation, "writing", "application", "open"),
    "image_writing": (ImageTask, "writing", "application", "open"),
    "reading_summary": (ReadingSummary, "writing", "application", "open"),
    "dictation": (Audio, "listening", "recall", "exact"),
    "audio_translation": (Audio, "listening", "recall", "soft"),
    "listening_comprehension": (Listening, "listening", "recognition", "exact"),
    "phonetic_discrimination": (Phonetic, "listening", "recognition", "exact"),
    "audio_cloze": (AudioCloze, "listening", "recall", "exact"),
    "progressive_listening": (Progressive, "listening", "recall", "soft"),
    "read_aloud": (ReadAloud, "speaking", "recognition", "open"),
    "oral_translation": (OralTranslation, "speaking", "recall", "open"),
    "monologue": (Speaking, "speaking", "application", "open"),
    "image_speaking": (ImageSpeaking, "speaking", "application", "open"),
    "debate": (Debate, "speaking", "application", "open"),
    "corrective_repetition": (Repetition, "speaking", "recall", "open"),
    "external_conversation": (External, "speaking", "application", "open"),
}
ActivityType = Literal[tuple(TYPES)]  # type: ignore[valid-type]


def skill_of(type_: str) -> str:
    return TYPES[type_][1]


def level_of(type_: str) -> str:
    return TYPES[type_][2]


def grading_of(type_: str) -> str:
    return TYPES[type_][3]


# ---------- Documentos ----------


class VocabularyItem(Strict):
    """Palavra ou expressão. O servidor cria o flashcard e exercícios derivados dos exemplos."""

    term: Short
    translation: Short
    pronunciation: str = ""
    explanation: str = ""
    kind: Literal["vocabulary", "expression", "grammar", "phonetic"] = "vocabulary"
    key: Key | None = None
    examples: list[Example] = []


class ConceptDef(Strict):
    key: Key
    term: Short
    kind: Literal["vocabulary", "expression", "grammar", "phonetic"] = "grammar"
    translation: str | None = None
    explanation: str = ""


class Activity(Strict):
    external_id: Key
    type: ActivityType
    difficulty: Difficulty = "intermediate"
    concepts: list[Key] = []
    prompt: Text
    payload: dict[str, Any]

    @model_validator(mode="after")
    def check_payload(self):
        try:
            clean = TYPES[self.type][0].model_validate(self.payload)
        except ValidationError as e:
            issues = "; ".join(f"payload.{'.'.join(map(str, i['loc']))}: {i['msg']}" for i in e.errors())
            raise ValueError(issues) from None
        if self.type == "cloze" and self.prompt.count(BLANK) != 1:
            raise ValueError(f"o prompt de cloze precisa de exatamente uma lacuna {BLANK}")
        self.payload = clean.model_dump()
        return self


class ActivityDocument(Strict):
    schema_version: Literal[1]
    language: Lang
    source: Key = "manual"
    concepts: list[ConceptDef] = []
    vocabulary: list[VocabularyItem] = []
    activities: list[Activity] = []

    @model_validator(mode="after")
    def unique_ids(self):
        repeated = [k for k, n in Counter(a.external_id for a in self.activities).items() if n > 1]
        if repeated:
            raise ValueError(f"external_id repetido no documento: {', '.join(repeated)}")
        return self


class FoundError(Strict):
    original: Short = Field(description="Trecho exato, como o usuário escreveu ou falou")
    correction: Short
    explanation: Text = Field(description="Explicação em português")
    category: Literal[
        "conjugation", "grammar", "vocabulary", "spelling", "preposition",
        "agreement", "word_order", "false_friend", "pronunciation", "other",
    ]
    concept: ConceptDef
    corrected_sentence: str = Field(default="", description="Frase completa já corrigida, que contém `correction`")
    translation: str = Field(default="", description="Tradução da frase corrigida em português")


class Evaluation(Strict):
    source: Literal["submission", "report"]
    id: int
    corrected_text: str | None = None
    feedback: str = ""
    score: int | None = Field(default=None, ge=0, le=100)
    errors: list[FoundError] = []


class AIResult(ActivityDocument):
    """Retorno completo da IA: diagnóstico, correções e novas atividades."""

    source: Key = "ai"
    diagnosis: str = ""
    priority_concepts: list[Key] = []
    evaluations: list[Evaluation] = []


def payload_schemas() -> dict[str, Any]:
    return {
        t: {"skill": skill, "grading": grading, "payload_schema": model.model_json_schema()}
        for t, (model, skill, _level, grading) in TYPES.items()
    }
