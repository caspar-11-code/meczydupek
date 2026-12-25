#!/usr/bin/env bash
# Przygotowanie katalogu bota na serwerze (Linux albo Ubuntu w WSL2).
#   cd /opt/meczydupek && sudo bash deploy/instaluj.sh
# Tworzy konto systemowe bota, katalogi i .env. Nie dotyka innych kontenerów, sterowników ani GPU.
# Bezpieczne do ponownego uruchomienia; niczego nie usuwa.
set -euo pipefail

cd "$(dirname "$0")/.."
KATALOG="$(pwd)"
KONTO=meczydupek

if [[ ${EUID} -ne 0 ]]; then
  echo "Uruchom przez sudo: sudo bash deploy/instaluj.sh" >&2
  exit 1
fi
command -v docker >/dev/null || { echo "Brak Docker Engine – zainstaluj go (po akceptacji) i uruchom ponownie." >&2; exit 1; }
docker compose version >/dev/null || { echo "Brak wtyczki Docker Compose." >&2; exit 1; }
[[ -f config/config.yaml ]] || { echo "Brak config/config.yaml w paczce." >&2; exit 1; }

echo "Katalog bota: ${KATALOG}"
if ! id "${KONTO}" >/dev/null 2>&1; then
  useradd --system --no-create-home --shell /usr/sbin/nologin "${KONTO}"
  echo "Utworzono konto systemowe ${KONTO}."
fi

mkdir -p data/exports data/backups data/logs dokumenty models
[[ -f .env ]] || cp .env.example .env

ustaw() {  # ustaw NAZWA WARTOŚĆ w .env bez dotykania innych linii
  if grep -q "^$1=" .env; then
    sed -i "s|^$1=.*|$1=$2|" .env
  else
    printf '%s=%s\n' "$1" "$2" >> .env
  fi
}
ustaw MDK_UID "$(id -u "${KONTO}")"
ustaw MDK_GID "$(id -g "${KONTO}")"
ustaw MDK_DOCS "./dokumenty"

chown -R "${KONTO}:${KONTO}" data
chmod -R o-rwx data
chmod -R a+rX config dokumenty
chgrp -R "${KONTO}" dokumenty       # panel administratora wgrywa tu i usuwa pliki; właściciel plików zostaje bez zmian
chmod -R g+rwX dokumenty
find dokumenty -type d -exec chmod g+s {} +
chown "${KONTO}:${KONTO}" .env
chmod 600 .env

cat <<'KONIEC'

Gotowe. Dalej:
  1. sudo nano .env            # wpisz JIRA_TOKEN i DISCORD_TOKEN (sam, nie pokazuj ich)
  2. sudo docker compose up -d --build
  3. sudo docker compose logs -f bot     # „Jira: projekt PROJ, elementów: …”
  4. Na Discordzie: /mdk-status, potem /mdk-podglad 14
KONIEC
