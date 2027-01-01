# Lingue

App pessoal para estudar **espanhol e inglês** a partir dos próprios erros. Combina 25 modalidades de exercício com
revisão espaçada e usa o Claude ou o ChatGPT para corrigir seus textos e criar atividades novas.

Roda no seu computador. O celular acessa pela sua VPN, com o navegador ou o app Android.

<p align="center">
  <img src="docs/img/hoje.png" width="24%" alt="Tela Hoje com a sessão diária, as revisões vencidas e as correções pendentes">
  <img src="docs/img/pares.png" width="24%" alt="Exercício de associação de pares em espanhol">
  <img src="docs/img/correcoes.png" width="24%" alt="Texto corrigido pela IA, com botões para aceitar ou descartar cada correção">
  <img src="docs/img/progresso.png" width="24%" alt="Progresso com acerto, retenção e minutos por dia">
</p>

## O que ele faz

- **Sessão diária variada:** mistura revisões vencidas, dificuldades, conteúdo novo e um desafio.
- **Erros viram estudo:** cada correção que você aceita gera exercícios sobre aquele ponto.
- **Quatro competências:** vocabulário, escrita, escuta e fala, com gravação de voz.
- **Conversa por voz:** gera um prompt para o ChatGPT com seus pontos fracos e guarda o relatório.
- **Aberto a agentes:** API REST documentada, CLI e servidor MCP.

| Descrever imagem | Conversa no ChatGPT | Inglês, tema escuro |
|:---:|:---:|:---:|
| <img src="docs/img/imagem.png" width="240" alt="Descrição escrita de uma cena num parque"> | <img src="docs/img/conversa.png" width="240" alt="Prompt de conversa gerado a partir dos conceitos fracos"> | <img src="docs/img/ingles-escuro.png" width="240" alt="Lista de modalidades de inglês no tema escuro"> |

<sub>Prints com dados de demonstração.</sub>

## Arquitetura

```mermaid
flowchart LR
    N[Navegador] --> A
    K[App Android] -->|HTTPS na VPN| A
    C[CLI] --> A
    M[Servidor MCP] --> A
    A[FastAPI] --> P[(PostgreSQL)]
    C <-->|analyze| I[Claude ou Codex CLI]
```

Só a API acessa o banco, e toda rota `/api/v1` exige token. A especificação original está em
[projeto_idiomas.md](projeto_idiomas.md).

| Pasta | Conteúdo |
|---|---|
| `backend/app` | API, regras de estudo e interface web (sem etapa de build) |
| `android` | App em Kotlin: WebView com voz e microfone nativos |
| `data/seeds` | Atividades iniciais de cada idioma |
| `cli.py`, `mcp_server.py` | Clientes da API |
| `tests` | Regras e fluxos completos contra PostgreSQL |

## Instalar e abrir

Requer Linux, Docker com Compose e Python 3.12.

```bash
git clone https://github.com/Harthuz/Lingue.git && cd Lingue
./setup.sh                        # cria .env, sobe os contêineres e carrega o conteúdo; pode repetir
.venv/bin/python cli.py token     # token para entrar
```

Abra http://127.0.0.1:8790. A documentação da API fica em `/docs`.

## Celular

1. Exponha a API só na sua rede Tailscale, com HTTPS:
   ```bash
   sudo tailscale serve --bg --https=9445 http://127.0.0.1:8790
   ```
2. Compile e instale o APK (requer Android SDK e JDK 17 ou superior; Android 10+ no celular):
   ```bash
   cd android && ./gradlew assembleDebug
   adb install -r app/build/outputs/apk/debug/app-debug.apk
   ```
3. No app, informe `https://<computador>.<rede>.ts.net:9445` e depois o token.

A interface vem do servidor, então mudanças nela não exigem reinstalar o APK. Não há modo offline.

## Adicionar palavras

Em **Ajustes**, uma por linha: `palavra = tradução | frase = tradução da frase`. Cada palavra vira cartão; cada frase
vira lacuna, ditado, tradução ou ordenação. A lacuna só é criada quando a palavra aparece na frase como foi escrita.
Pela CLI: `cli.py words palavras.csv -l en` (colunas `term,translation,pronunciation,example,example_translation`).

## Análise por IA

```bash
.venv/bin/python cli.py analyze -l es --provider claude   # Claude Code
.venv/bin/python cli.py analyze -l en --provider codex    # ChatGPT, pelo Codex CLI
```

O comando envia estatísticas, erros, textos e relatórios pendentes ao modelo, valida o JSON e importa o resultado.
Gravações não são enviadas. `--dry-run` só valida. As correções ficam como propostas em **Escrita** e **Conversa**;
aceitar uma delas cria cartão e exercícios. Com `--accept`, entram direto.

Sem CLI: Ajustes → *Copiar prompt de análise*, cole em qualquer chat e importe a resposta.

Outros comandos: `stats`, `errors`, `export --format json|prompt|csv`, `import arquivo.json [--dry-run]`.

## MCP

No Claude Code, o `.mcp.json` já registra o servidor ao abrir esta pasta. No Codex:

```bash
codex mcp add lingue -- "$PWD/.venv/bin/python" "$PWD/mcp_server.py"
```

Depois é só pedir: “analise meu espanhol dos últimos 30 dias e crie exercícios” ou “adicione estas palavras ao inglês: …”.

## Regras de estudo

- Cartão: três avaliações positivas seguidas encerram a rodada. Depois, 1, 3, 7, 15 e 30 dias.
- Acertar antes do vencimento não avança o intervalo. Errar recua um estágio e traz a palavra para hoje.
- Cada conceito tem três níveis: reconhecer, recordar e aplicar. “Domina” exige recordar e aplicar.
- Acento trocado conta como acerto, com aviso, e entra na lista de erros.
- Em traduções, resposta diferente da referência não é marcada como errada: você compara, decide, e a IA avalia depois.
- Sessão: 40% revisão, 30% dificuldades, 20% novo e 10% desafios (Ajustes).

## Novo idioma

`PUT /api/v1/languages/fr` com `{"name": "Francês", "native_name": "Français", "speech_locale": "fr-FR"}` e depois
importe atividades. Modelos em `data/seeds/`.

## Testes e backup

```bash
.venv/bin/pytest                                              # usa um banco temporário
docker exec lingue_db pg_dump -U lingue lingue > backup.sql   # gravações: data/media/
```
