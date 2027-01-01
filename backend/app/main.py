from __future__ import annotations

import csv
import hmac
import io
import json
import secrets
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from . import config, service
from .contracts import (
    ActivityDocument, ActivityType, AIResult, Example, Lang, Short, Text, VocabularyItem, payload_schemas,
)
from .db import close_pool, open_pool, tx

STATIC = Path(__file__).parent / "static"
AUDIO_TYPES = {"audio/webm": "webm", "audio/mp4": "m4a", "audio/ogg": "ogg", "audio/mpeg": "mp3",
               "audio/wav": "wav", "audio/x-wav": "wav", "audio/aac": "aac"}


@asynccontextmanager
async def lifespan(_: FastAPI):
    if len(config.API_TOKEN) < 24:
        raise RuntimeError("LINGUE_API_TOKEN ausente ou curto demais; rode ./setup.sh")
    config.MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    open_pool()
    yield
    close_pool()


app = FastAPI(
    title="Lingue API", version="1.0.0", lifespan=lifespan,
    description="Estudo adaptativo de idiomas. Autenticação: `Authorization: Bearer <LINGUE_API_TOKEN>`.",
)
bearer = HTTPBearer(auto_error=False)


def authorize(cred: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]) -> None:
    given = cred.credentials if cred else ""
    if not hmac.compare_digest(given.encode(), config.API_TOKEN.encode()):
        raise HTTPException(401, "Token ausente ou inválido.", {"WWW-Authenticate": "Bearer"})


api = APIRouter(prefix="/api/v1", dependencies=[Depends(authorize)])


@app.exception_handler(service.DomainError)
async def domain_error(_: Request, e: service.DomainError):
    return JSONResponse({"detail": str(e)}, e.status)


def issues(errors: Any) -> list[dict]:
    return [{"path": ".".join(str(p) for p in e["loc"] if p != "body"), "message": e["msg"]} for e in errors]


@app.exception_handler(RequestValidationError)
async def invalid_request(_: Request, e: RequestValidationError):
    return JSONResponse({"detail": "Dados inválidos.", "issues": issues(e.errors())}, 422)


@app.exception_handler(ValidationError)
async def invalid_document(_: Request, e: ValidationError):
    return JSONResponse({"detail": "Dados inválidos.", "issues": issues(e.errors())}, 422)


@app.middleware("http")
async def headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    if not request.url.path.startswith(("/docs", "/redoc")):
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' https: data:; media-src 'self' blob:; style-src 'self'; "
            "frame-ancestors 'none'; base-uri 'none'")
    # Sempre revalida, para o WebView pegar a interface nova sem reinstalar o APK.
    response.headers["Cache-Control"] = "no-store" if request.url.path.startswith("/api") else "no-cache"
    return response


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


Days = Annotated[int, Query(ge=1, le=365)]
Limit = Annotated[int, Query(ge=1, le=200)]


# ---------- Geral ----------


@app.get("/health", operation_id="health", tags=["geral"])
def health():
    with tx() as c:
        c.execute("SELECT 1")
    return {"status": "ok"}


class LanguageBody(Body):
    name: Short
    native_name: Short
    speech_locale: Annotated[str, Field(pattern=r"^[a-z]{2,3}-[A-Z]{2}$")]
    enabled: bool = True


@api.get("/languages", operation_id="list_languages", tags=["geral"])
def languages():
    """Idiomas disponíveis para estudo."""
    with tx() as c:
        return service.list_languages(c)


@api.put("/languages/{code}", operation_id="save_language", tags=["geral"])
def put_language(code: Lang, body: LanguageBody):
    """Adiciona ou altera um idioma; nenhuma mudança de código é necessária."""
    with tx() as c:
        return c.execute(
            """INSERT INTO languages (code, name, native_name, speech_locale, enabled) VALUES (%s,%s,%s,%s,%s)
               ON CONFLICT (code) DO UPDATE SET name = EXCLUDED.name, native_name = EXCLUDED.native_name,
                 speech_locale = EXCLUDED.speech_locale, enabled = EXCLUDED.enabled RETURNING *""",
            (code, body.name, body.native_name, body.speech_locale, body.enabled)).fetchone()


class Mix(Body):
    review: int = Field(ge=0, le=100)
    difficulty: int = Field(ge=0, le=100)
    new: int = Field(ge=0, le=100)
    challenge: int = Field(ge=0, le=100)


class SettingsBody(Body):
    language: Lang | None = None
    level: Literal["beginner", "intermediate", "advanced"] | None = None
    session_size: int | None = Field(None, ge=3, le=40)
    daily_goal_minutes: int | None = Field(None, ge=1, le=240)
    intervals_days: list[Annotated[int, Field(ge=1, le=365)]] | None = Field(None, min_length=1, max_length=10)
    mix: Mix | None = None
    disabled_types: list[ActivityType] | None = None

    @field_validator("intervals_days")
    @classmethod
    def ascending(cls, v):
        if v and v != sorted(set(v)):
            raise ValueError("os intervalos precisam ser crescentes")
        return v


@api.get("/settings", operation_id="get_settings", tags=["geral"])
def settings():
    with tx() as c:
        return service.get_settings(c)


@api.patch("/settings", operation_id="update_settings", tags=["geral"])
def patch_settings(body: SettingsBody):
    with tx() as c:
        return service.save_settings(c, body.model_dump(exclude_none=True))


# ---------- Estudo ----------


class SessionBody(Body):
    language: Lang
    size: int | None = Field(None, ge=1, le=40)


@api.post("/sessions", operation_id="create_session", tags=["estudo"])
def create_session(body: SessionBody):
    """Monta a sessão do dia: 40% revisão, 30% dificuldades, 20% novo, 10% desafio (configurável)."""
    with tx() as c:
        return service.create_session(c, body.language, body.size)


@api.post("/sessions/{session_id}/finish", operation_id="finish_session", tags=["estudo"])
def finish_session(session_id: int):
    with tx() as c:
        return service.finish_session(c, session_id)


@api.get("/flashcards/queue", operation_id="flashcard_queue", tags=["estudo"])
def flashcards(language: Lang, limit: Limit = 20):
    """Cartões vencidos ou nunca vistos."""
    with tx() as c:
        return service.flashcard_queue(c, language, limit)


@api.get("/activities/types", operation_id="list_activity_types", tags=["estudo"])
def types(language: Lang):
    """Modalidades com competência, forma de correção e quantidade disponível."""
    with tx() as c:
        return service.count_by_type(c, language)


@api.get("/activities", operation_id="list_activities", tags=["estudo"])
def activities(language: Lang, type: ActivityType | None = None, limit: Limit = 50, offset: Annotated[int, Query(ge=0)] = 0):
    with tx() as c:
        return service.list_activities(c, language, type, limit, offset)


@api.get("/activities/{activity_id}", operation_id="get_activity", tags=["estudo"])
def activity(activity_id: int):
    with tx() as c:
        return service.get_activity(c, activity_id)


@api.delete("/activities/{activity_id}", operation_id="archive_activity", tags=["estudo"])
def archive(activity_id: int):
    """Arquiva: some das sessões, mas o histórico de tentativas continua."""
    with tx() as c:
        service.get_activity(c, activity_id)
        c.execute("UPDATE activities SET active = false WHERE id = %s", (activity_id,))
    return {"id": activity_id, "active": False}


class Response(Body):
    text: str | None = Field(None, max_length=20000)
    pairs: dict[str, str] | None = None
    answers: list[str | None] | None = None


class AttemptBody(Body):
    activity_id: int
    response: Response = Response()
    self_rating: int | None = Field(None, ge=1, le=4, description="1 muito ruim, 2 ruim, 3 bom, 4 muito bom")
    duration_ms: int = Field(0, ge=0)
    session_id: int | None = None
    media_id: int | None = None


@api.post("/attempts", operation_id="record_attempt", tags=["estudo"])
def attempt(body: AttemptBody):
    """Corrige e grava. Se vier `needs_self_rating`, nada foi gravado: reenvie com `self_rating`."""
    with tx() as c:
        return service.record_attempt(
            c, body.activity_id, body.response.model_dump(exclude_none=True), body.self_rating,
            body.duration_ms, body.session_id, body.media_id)


@api.post("/media", operation_id="upload_media", tags=["estudo"])
def upload(file: Annotated[UploadFile, File()]):
    mime = (file.content_type or "").split(";")[0].strip()
    if mime not in AUDIO_TYPES:
        raise HTTPException(415, "Envie um arquivo de áudio.")
    data = file.file.read(config.MAX_MEDIA_BYTES + 1)
    if len(data) > config.MAX_MEDIA_BYTES:
        raise HTTPException(413, "O áudio passa de 25 MB.")
    if not data:
        raise HTTPException(422, "O áudio está vazio.")
    name = f"{secrets.token_hex(16)}.{AUDIO_TYPES[mime]}"
    (config.MEDIA_DIR / name).write_bytes(data)
    with tx() as c:
        return c.execute("INSERT INTO media (filename, mime, size) VALUES (%s,%s,%s) RETURNING id, mime, size",
                         (name, mime, len(data))).fetchone()


@api.get("/media/{media_id}", operation_id="get_media", tags=["estudo"])
def media(media_id: int):
    with tx() as c:
        row = c.execute("SELECT * FROM media WHERE id = %s", (media_id,)).fetchone()
    if not row or not (config.MEDIA_DIR / row["filename"]).is_file():
        raise HTTPException(404, "Áudio não encontrado.")
    return FileResponse(config.MEDIA_DIR / row["filename"], media_type=row["mime"])


# ---------- Escrita, conversa, erros ----------


@api.get("/submissions", operation_id="list_submissions", tags=["correção"])
def submissions(language: Lang, status: Literal["pending", "evaluated", "no_text"] | None = None, limit: Limit = 50):
    """Textos e respostas do usuário, com a correção da IA quando houver."""
    with tx() as c:
        return service.list_submissions(c, language, status, limit)


@api.get("/errors", operation_id="list_errors", tags=["correção"])
def errors(language: Lang, days: Days = 30, status: Literal["proposed", "accepted", "rejected"] | None = None, limit: Limit = 100):
    """Erros com trecho original, correção, explicação e recorrência por conceito."""
    with tx() as c:
        return service.list_errors(c, language, days, status, limit)


class Decision(Body):
    accept: bool


@api.post("/errors/{error_id}/decision", operation_id="decide_correction", tags=["correção"])
def decision(error_id: int, body: Decision):
    """Aceita ou rejeita uma correção proposta pela IA. Aceitar gera cartão e exercícios."""
    with tx() as c:
        return service.decide_error(c, error_id, body.accept)


class PromptBody(Body):
    language: Lang
    topic: Short
    level: Short = "intermediário"
    goals: str = Field("", max_length=1000)


@api.post("/conversations/prompt", operation_id="conversation_prompt", tags=["conversa"])
def conversation_prompt(body: PromptBody):
    """Gera o prompt para conversar por voz no ChatGPT, com conceitos fracos e erros anteriores."""
    with tx() as c:
        return service.conversation_prompt(c, body.language, body.topic, body.level, body.goals)


class ReportBody(Body):
    language: Lang
    topic: Short
    level: str = Field("", max_length=100)
    prompt: str = Field("", max_length=20000)
    report: str = Field(min_length=1, max_length=100000)


@api.post("/conversations/reports", operation_id="save_conversation_report", tags=["conversa"])
def add_report(body: ReportBody):
    """Guarda o relatório original, sem alterá-lo, para a próxima análise."""
    with tx() as c:
        return service.save_report(c, body.language, body.topic, body.level, body.prompt, body.report)


@api.get("/conversations/reports", operation_id="list_conversation_reports", tags=["conversa"])
def reports(language: Lang, status: Literal["pending", "evaluated"] | None = None, limit: Limit = 50):
    with tx() as c:
        return service.list_reports(c, language, status, limit)


class ShadowingBody(Body):
    language: Lang
    title: Short
    minutes: int = Field(ge=1, le=600)
    difficulties: str = Field("", max_length=4000)
    practiced_on: date | None = None


@api.post("/shadowing", operation_id="log_shadowing", tags=["conversa"])
def add_shadowing(body: ShadowingBody):
    with tx() as c:
        service.require_language(c, body.language)
        return c.execute(
            """INSERT INTO shadowing_logs (language, title, minutes, difficulties, practiced_on)
               VALUES (%s,%s,%s,%s,COALESCE(%s, CURRENT_DATE)) RETURNING *""",
            (body.language, body.title, body.minutes, body.difficulties, body.practiced_on)).fetchone()


@api.get("/shadowing", operation_id="list_shadowing", tags=["conversa"])
def shadowing(language: Lang, limit: Limit = 30):
    with tx() as c:
        return c.execute("SELECT * FROM shadowing_logs WHERE language = %s ORDER BY practiced_on DESC, id DESC LIMIT %s",
                         (language, limit)).fetchall()


# ---------- Progresso ----------


@api.get("/stats", operation_id="get_stats", tags=["progresso"])
def get_stats(language: Lang, days: Days = 7):
    """Desempenho por competência e modalidade, retenção, revisões vencidas e erros recorrentes."""
    with tx() as c:
        return service.stats(c, language, days)


@api.get("/concepts", operation_id="list_concepts", tags=["progresso"])
def concepts(language: Lang, search: Annotated[str, Query(max_length=100)] = "", limit: Limit = 100):
    """Conceitos com estágio por nível (reconhecer, recordar, aplicar), dos mais problemáticos aos mais firmes."""
    with tx() as c:
        return service.concept_progress(c, language, limit, search)


# ---------- Importação, exportação e IA ----------


class VocabularyBody(Body):
    language: Lang
    items: list[VocabularyItem] = Field(min_length=1, max_length=300)


@api.post("/vocabulary", operation_id="add_vocabulary", tags=["conteúdo"])
def vocabulary(body: VocabularyBody):
    """Adiciona palavras e frases; cria cartões, lacunas, traduções, ditados e ordenação a partir dos exemplos."""
    with tx() as c:
        return service.import_document(c, ActivityDocument(
            schema_version=1, language=body.language, source="vocabulary", vocabulary=body.items))


@api.post("/activities/import", operation_id="import_activities", tags=["conteúdo"])
def import_activities(body: ActivityDocument, dry_run: bool = False):
    """Importa atividades. É tudo ou nada; `dry_run` só valida."""
    with tx() as c:
        result = service.import_document(c, body)
        if dry_run:
            c.rollback()
    return {**result, "dry_run": dry_run}


class CsvBody(Body):
    language: Lang
    csv: str = Field(min_length=1, max_length=2_000_000)


@api.post("/vocabulary/csv", operation_id="import_vocabulary_csv", tags=["conteúdo"])
def import_csv(body: CsvBody):
    """Colunas: term, translation e, opcionais, pronunciation, example, example_translation."""
    text = body.csv.lstrip("\ufeff")
    delimiter = ";" if text.splitlines()[0].count(";") > text.splitlines()[0].count(",") else ","
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    if not {"term", "translation"} <= set(reader.fieldnames or []):
        raise HTTPException(422, "A primeira linha precisa ter as colunas term e translation.")
    items = []
    for row in reader:
        example = (row.get("example") or "").strip()
        items.append(VocabularyItem(
            term=row["term"] or "", translation=row["translation"] or "", pronunciation=row.get("pronunciation") or "",
            examples=[Example(text=example, translation=row.get("example_translation") or "")] if example else []))
    with tx() as c:
        return service.import_document(c, ActivityDocument(
            schema_version=1, language=body.language, source="csv", vocabulary=items))


@api.get("/vocabulary/csv", operation_id="export_vocabulary_csv", tags=["conteúdo"])
def export_csv(language: Lang):
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["term", "translation", "pronunciation", "example", "example_translation"])
    with tx() as c:
        for r in c.execute("SELECT * FROM concepts WHERE language = %s AND translation IS NOT NULL ORDER BY id", (language,)):
            ex = (r["examples"] or [{}])[0]
            w.writerow([r["term"], r["translation"], r["pronunciation"] or "", ex.get("text", ""), ex.get("translation", "")])
    return {"language": language, "csv": out.getvalue()}


class LegacyBody(Body):
    language: Lang = "es"
    data: dict[str, Any]


@api.post("/import/legacy", operation_id="import_legacy_backup", tags=["conteúdo"])
def legacy(body: LegacyBody):
    """Importa o backup do app anterior ({"words": [...]}), preservando o progresso."""
    try:
        with tx() as c:
            return service.import_legacy(c, body.language, body.data)
    except (KeyError, TypeError, AttributeError) as e:
        raise HTTPException(422, f"Backup em formato inesperado: {e!r}") from None


@api.get("/ai/context", operation_id="get_study_context", tags=["ia"])
def ai_context(language: Lang, days: Days = 30, source: Annotated[str, Query(max_length=60)] = "api"):
    """Relatório para a IA: estatísticas, conceitos, erros, textos e conversas pendentes."""
    with tx() as c:
        return service.export_context(c, language, days, source)


@api.get("/ai/contract", operation_id="get_ai_contract", tags=["ia"])
def ai_contract(language: Lang):
    """Instruções e JSON Schemas que a resposta da IA deve seguir."""
    with tx() as c:
        lang, level = service.require_language(c, language), service.get_settings(c)["level"]
    return {
        "instructions": service.INSTRUCTIONS.format(name=lang["name"].lower(), level=level),
        "result_schema": AIResult.model_json_schema(),
        "activity_types": payload_schemas(),
    }


@api.get("/ai/prompt", operation_id="get_ai_prompt", tags=["ia"])
def ai_prompt(language: Lang, days: Days = 30, source: Annotated[str, Query(max_length=60)] = "prompt"):
    """Prompt completo (contrato + dados) para colar em qualquer modelo."""
    contract = ai_contract(language)
    context = jsonable_encoder(ai_context(language, days, source))
    dump = lambda v: json.dumps(v, ensure_ascii=False, separators=(",", ":"))  # noqa: E731
    return {"prompt": "\n\n".join([
        contract["instructions"],
        "result_schema:\n" + dump(contract["result_schema"]),
        "activity_types:\n" + dump(contract["activity_types"]),
        "study_data:\n" + dump(context),
    ])}


@api.post("/ai/results", operation_id="submit_ai_result", tags=["ia"])
def ai_results(body: AIResult, auto_accept: bool = False, dry_run: bool = False):
    """Recebe diagnóstico, correções e atividades. As correções esperam revisão do usuário, salvo `auto_accept`."""
    with tx() as c:
        result = service.apply_ai_result(c, body, auto_accept)
        if dry_run:
            c.rollback()
    return {**result, "dry_run": dry_run}


@api.get("/ai/diagnosis", operation_id="get_last_diagnosis", tags=["ia"])
def diagnosis(language: Lang):
    with tx() as c:
        row = c.execute(
            """SELECT created_at, source, payload->>'diagnosis' AS diagnosis, payload->'priority_concepts' AS priority_concepts
               FROM ai_batches WHERE language = %s AND direction = 'import' AND payload->>'diagnosis' <> ''
               ORDER BY id DESC LIMIT 1""", (language,)).fetchone()
    return row or {"diagnosis": None}


app.include_router(api)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(STATIC / "index.html")
