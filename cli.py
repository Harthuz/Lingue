#!/usr/bin/env python3
"""CLI do Lingue. Tudo passa pela API; o banco nunca é acessado diretamente."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

from lingue_client import ApiError, call, setting

ROOT = Path(__file__).resolve().parent
EXPORTS = ROOT / "exports"


def dump(data) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2))


def pct(row: dict) -> str:
    return f"{100 * row['correct'] / row['graded']:.0f}%" if row["graded"] else "—"


def read_json(path: str) -> dict:
    text = sys.stdin.read() if path == "-" else Path(path).read_text()
    return json.loads(text)


def cmd_stats(a) -> None:
    s = call("GET", "/stats", params={"language": a.language, "days": a.days})
    if a.json:
        return dump(s)
    c, t = s["counts"], s["totals"]
    print(f"{a.language} · últimos {a.days} dias")
    print(f"  {t['attempts']} respostas, {pct(t)} de acerto, {t['duration_ms'] / 60000:.0f} min, {s['streak_days']} dias seguidos")
    print(f"  {c['due_reviews']} revisões vencidas, {c['pending_submissions']} textos e {c['pending_reports']} relatórios sem análise, "
          f"{c['proposed_corrections']} correções para revisar")
    for r in s["by_type"]:
        print(f"  {r['type']:<26}{r['evaluation']:<15}{r['attempts']:>4}  {pct(r):>5}")
    for r in s["recurring_errors"]:
        print(f"  {r['occurrences']}x {r['term']}: {r['last_original']} → {r['last_correction']}")


def cmd_errors(a) -> None:
    rows = call("GET", "/errors", params={"language": a.language, "days": a.days, "status": a.status})
    if a.json:
        return dump(rows)
    for r in rows:
        print(f"#{r['id']} [{r['status']}] {r['original']} → {r['correction']}  ({r['term'] or r['category']})")
        if r["explanation"]:
            print(f"    {r['explanation']}")
    if not rows:
        print("Nenhum erro no período.")


def cmd_export(a) -> None:
    if a.format == "prompt":
        print(call("GET", "/ai/prompt", params={"language": a.language, "days": a.days, "source": "cli"})["prompt"])
    elif a.format == "csv":
        print(call("GET", "/vocabulary/csv", params={"language": a.language})["csv"], end="")
    else:
        dump(call("GET", "/ai/context", params={"language": a.language, "days": a.days, "source": "cli"}))


def show_import(r: dict) -> None:
    prefix = "Validado, nada gravado" if r.get("dry_run") else "Importado"
    print(f"{prefix}: {r['created']} atividades novas, {r['updated']} atualizadas, {r['unchanged']} iguais.")
    if "evaluations" in r:
        print(f"{r['evaluations']} textos avaliados, {r['errors_proposed']} correções "
              + ("aceitas." if r["errors_accepted"] else "propostas. Revise na tela Escrita ou Conversa."))
    for w in r["warnings"]:
        print("  aviso:", w)


def submit(data: dict, dry_run: bool = False, accept: bool = False) -> dict:
    if "words" in data:
        if dry_run:
            raise ApiError("O backup antigo não tem modo de validação; importe sem --dry-run.")
        return call("POST", "/import/legacy", body={"language": "es", "data": data})
    if {"evaluations", "diagnosis", "priority_concepts"} & set(data):
        return call("POST", "/ai/results", params={"dry_run": dry_run, "auto_accept": accept}, body=data)
    return call("POST", "/activities/import", params={"dry_run": dry_run}, body=data)


def cmd_import(a) -> None:
    show_import(submit(read_json(a.file), a.dry_run, a.accept))


def cmd_words(a) -> None:
    if a.file.endswith(".csv"):
        show_import(call("POST", "/vocabulary/csv", body={"language": a.language, "csv": Path(a.file).read_text()}))
    else:
        data = read_json(a.file)
        show_import(call("POST", "/vocabulary", body={
            "language": a.language, "items": data if isinstance(data, list) else data["items"]}))


def cmd_seed(_a) -> None:
    backup = ROOT / "espanhol-backup.json"
    if backup.is_file():
        print("Seu backup de espanhol:")
        show_import(submit(json.loads(backup.read_text())))
    for path in sorted((ROOT / "data" / "seeds").glob("*.json")):
        print(f"Atividades iniciais ({path.stem}):")
        show_import(submit(json.loads(path.read_text())))


def run_model(provider: str, model: str | None, prompt: str) -> str:
    """Roda o modelo sem ferramentas e fora do projeto: ele só lê o prompt e responde."""
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "answer.txt"
        if provider == "claude":
            cmd = ["claude", "-p", "--tools", "", "--strict-mcp-config", "--no-session-persistence"]
        else:
            cmd = ["codex", "exec", "--sandbox", "read-only", "--skip-git-repo-check", "--ephemeral", "-o", str(out)]
        if model:
            cmd += ["--model", model]
        if provider == "codex":
            cmd.append("-")
        try:
            r = subprocess.run(cmd, input=prompt, text=True, capture_output=True, cwd=tmp, timeout=1200)
        except FileNotFoundError:
            raise ApiError(f"O comando '{provider}' não está instalado.") from None
        except subprocess.TimeoutExpired:
            raise ApiError(f"{provider} não terminou em 20 minutos.") from None
        if r.returncode:
            raise ApiError(f"{provider} falhou:\n{(r.stderr or r.stdout).strip()[-1500:]}")
        return out.read_text() if out.is_file() else r.stdout


def extract_json(text: str) -> dict:
    start = text.find("{")
    if start < 0:
        raise ValueError("a resposta não contém JSON")
    return json.JSONDecoder().raw_decode(text[start:])[0]


def cmd_analyze(a) -> None:
    prompt = call("GET", "/ai/prompt", params={"language": a.language, "days": a.days, "source": a.provider})["prompt"]
    EXPORTS.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    print(f"Analisando com {a.provider}. Isso pode levar alguns minutos.", file=sys.stderr)
    ask = prompt
    for attempt in (1, 2):
        answer = run_model(a.provider, a.model, ask)
        saved = EXPORTS / f"{stamp}-{a.language}-{a.provider}-{attempt}.json"
        saved.write_text(answer)
        try:
            data = extract_json(answer)
            data["source"] = a.provider
            submit_result = call("POST", "/ai/results", params={"dry_run": True}, body=data)
            break
        except (ValueError, ApiError) as e:
            if attempt == 2:
                raise ApiError(f"A resposta continuou inválida; nada foi gravado. Ela está em {saved}\n{e}") from None
            print("A resposta não passou na validação; pedindo correção.", file=sys.stderr)
            ask = (f"{prompt}\n\nSua resposta anterior foi rejeitada:\n{e}\n\nResposta anterior:\n{answer}\n\n"
                   "Devolva o objeto JSON completo e corrigido.")
    if not a.dry_run:
        submit_result = call("POST", "/ai/results", params={"auto_accept": a.accept}, body=data)
    print(data.get("diagnosis", ""), end="\n\n")
    show_import(submit_result)
    print(f"Resposta guardada em {saved}")


def cmd_token(_a) -> None:
    print(setting("LINGUE_API_TOKEN"))


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(required=True)

    def add(name, fn, help_, days=None, language=True):
        s = sub.add_parser(name, help=help_)
        s.set_defaults(fn=fn)
        if language:
            s.add_argument("-l", "--language", default="es", help="es, en… (padrão: es)")
        if days:
            s.add_argument("--days", type=int, default=days)
        return s

    add("stats", cmd_stats, "desempenho por modalidade", 7).add_argument("--json", action="store_true")
    s = add("errors", cmd_errors, "erros do período", 30)
    s.add_argument("--status", choices=["proposed", "accepted", "rejected"])
    s.add_argument("--json", action="store_true")
    s = add("export", cmd_export, "relatório para a IA (json), prompt completo ou vocabulário em csv", 30)
    s.add_argument("--format", choices=["json", "prompt", "csv"], default="json")
    s = add("import", cmd_import, "importa atividades, retorno da IA ou o backup antigo", language=False)
    s.add_argument("file", help="arquivo JSON ou - para a entrada padrão")
    s.add_argument("--dry-run", action="store_true", help="só valida")
    s.add_argument("--accept", action="store_true", help="aceita as correções sem revisão")
    s = add("words", cmd_words, "adiciona palavras e frases (csv ou json)")
    s.add_argument("file")
    s = add("analyze", cmd_analyze, "analisa com Claude ou ChatGPT (codex) e importa o resultado", 30)
    s.add_argument("--provider", choices=["claude", "codex"], default="claude")
    s.add_argument("--model")
    s.add_argument("--dry-run", action="store_true", help="analisa e valida, sem gravar")
    s.add_argument("--accept", action="store_true", help="aceita as correções sem revisão")
    add("seed", cmd_seed, "carrega o backup e as atividades iniciais", language=False)
    add("token", cmd_token, "mostra o token de acesso", language=False)
    a = p.parse_args()
    try:
        a.fn(a)
    except (ApiError, OSError, json.JSONDecodeError, KeyError) as e:
        print(f"Erro: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
