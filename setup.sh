#!/usr/bin/env bash
# Prepara segredos, dependências, banco, API e conteúdo inicial. Pode ser repetido sem perder dados.
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -f .env ]; then
  password=$(python3 -c 'import secrets; print(secrets.token_hex(24))')
  token=$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')
  (umask 077; cat > .env <<EOF
POSTGRES_PASSWORD=$password
LINGUE_API_TOKEN=$token
LINGUE_API_URL=http://127.0.0.1:8790
DATABASE_URL=postgresql://lingue:$password@127.0.0.1:5436/lingue
TZ=America/Sao_Paulo
LINGUE_UID=$(id -u)
LINGUE_GID=$(id -g)
EOF
  )
  echo "Segredos criados em .env"
fi

[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -q -r requirements.txt

if docker compose version >/dev/null 2>&1; then compose="docker compose"; else compose="docker-compose"; fi
$compose up -d --build

printf 'Aguardando a API'
for _ in $(seq 60); do
  curl -fs http://127.0.0.1:8790/health >/dev/null && ready=1 && break
  printf '.'; sleep 1
done
echo
[ "${ready:-}" ] || { echo "A API não respondeu. Veja: $compose logs api"; exit 1; }

.venv/bin/python cli.py seed
echo
echo "Pronto: http://127.0.0.1:8790"
echo "Para ver o token de acesso: .venv/bin/python cli.py token"
