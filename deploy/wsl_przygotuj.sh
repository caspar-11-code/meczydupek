#!/usr/bin/env bash
# Przygotowanie dystrybucji WSL2 "meczydupek" (Ubuntu 24.04) pod bota – serwer z Windows.
# Uruchamiać jako root w tej dystrybucji, po kolei:
#   wsl -d meczydupek -u root -- bash /mnt/c/meczydupek_EXE/deploy/wsl_przygotuj.sh system
#   wsl --terminate meczydupek
#   wsl -d meczydupek -u root -- bash /mnt/c/meczydupek_EXE/deploy/wsl_przygotuj.sh docker
#   wsl -d meczydupek -u root -- bash /mnt/c/meczydupek_EXE/deploy/wsl_przygotuj.sh gpu     # etap AI
# Bezpieczne do ponownego uruchomienia. Nie zmienia innych dystrybucji WSL ani ustawień Windows.
set -euo pipefail

KONTO=meczydupek
ID_KONTA=10001
DANE=/var/lib/meczydupek
export DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a
APT_OPCJE=(-y -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold)

[[ ${EUID} -eq 0 ]] || { echo "Uruchom jako root: wsl -d meczydupek -u root -- bash $0 ..." >&2; exit 1; }

etap_system() {
  cat > /etc/wsl.conf <<'EOF'
# Dystrybucja tylko dla bota Meczydupek.
[boot]
systemd=true

[user]
default=root

[interop]
# Bez uruchamiania programow Windows z Linuksa i bez sciezek Windows w PATH.
enabled=false
appendWindowsPath=false
EOF
  echo "Zapisano /etc/wsl.conf. Dalej: wsl --terminate meczydupek, potem etap 'docker'."
}

etap_docker() {
  [[ "$(ps -p 1 -o comm=)" == systemd ]] || { echo "systemd nie dziala – najpierw etap 'system' i wsl --terminate meczydupek." >&2; exit 1; }

  # Siec WSL jest wspolna dla wszystkich dystrybucji na tym komputerze (takze cudzych), dlatego Docker
  # nie tworzy mostka, nie zmienia regul zapory ani przekazywania pakietow. Kontenery korzystaja z sieci
  # systemu (network_mode: host w docker-compose.override.yml). Plik musi powstac PRZED instalacja Dockera.
  install -d -m 755 /etc/docker
  if [[ ! -f /etc/docker/daemon.json ]]; then
    cat > /etc/docker/daemon.json <<'EOF'
{
  "bridge": "none",
  "iptables": false,
  "ip6tables": false,
  "ip-forward": false,
  "ip-masq": false,
  "log-driver": "json-file",
  "log-opts": {"max-size": "10m", "max-file": "5"}
}
EOF
  fi

  apt-get update
  apt-get "${APT_OPCJE[@]}" upgrade
  apt-get "${APT_OPCJE[@]}" install ca-certificates curl gnupg sqlite3
  install -m 0755 -d /etc/apt/keyrings
  if [[ ! -s /etc/apt/keyrings/docker.asc ]]; then
    curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
    chmod a+r /etc/apt/keyrings/docker.asc
  fi
  . /etc/os-release
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu ${VERSION_CODENAME} stable" \
    > /etc/apt/sources.list.d/docker.list
  apt-get update
  apt-get "${APT_OPCJE[@]}" install docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
  systemctl enable --now containerd docker

  # Konto systemowe bota i katalogi danych (na dysku Linuksa – pewniej dla bazy SQLite niz dysk Windows).
  getent group "${KONTO}" >/dev/null || groupadd --system --gid "${ID_KONTA}" "${KONTO}"
  id "${KONTO}" >/dev/null 2>&1 || useradd --system --uid "${ID_KONTA}" --gid "${ID_KONTA}" \
    --no-create-home --shell /usr/sbin/nologin "${KONTO}"
  install -d -m 755 "${DANE}"
  install -d -m 750 -o "${ID_KONTA}" -g "${ID_KONTA}" "${DANE}/data" "${DANE}/data/exports" "${DANE}/data/backups" "${DANE}/data/logs"
  install -d -m 700 "${DANE}/models"
  # punkt montowania pliku z planem (sam plan jest w C:\meczydupek_EXE\data\plan_seed.json)
  [[ -e "${DANE}/data/plan_seed.json" ]] || install -m 644 /dev/null "${DANE}/data/plan_seed.json"

  echo "--- kontrola"
  docker version --format 'Docker {{.Server.Version}}'
  docker compose version
  echo "uslugi: docker $(systemctl is-enabled docker)/$(systemctl is-active docker)"
  if ip link show docker0 >/dev/null 2>&1; then echo "UWAGA: istnieje docker0"; else echo "siec: brak mostka docker0 (dobrze)"; fi
  echo "ip_forward=$(cat /proc/sys/net/ipv4/ip_forward) (ma zostac 0)"
}

etap_gpu() {
  [[ -s /usr/share/keyrings/nvidia-container-toolkit-keyring.gpg ]] || \
    curl -fsSL https://nvidia.github.io/libnvidia-container/gpgkey | gpg --dearmor -o /usr/share/keyrings/nvidia-container-toolkit-keyring.gpg
  curl -fsSL https://nvidia.github.io/libnvidia-container/stable/deb/nvidia-container-toolkit.list \
    | sed 's#deb https://#deb [signed-by=/usr/share/keyrings/nvidia-container-toolkit-keyring.gpg] https://#g' \
    > /etc/apt/sources.list.d/nvidia-container-toolkit.list
  apt-get update
  apt-get "${APT_OPCJE[@]}" install nvidia-container-toolkit
  nvidia-ctk runtime configure --runtime=docker
  systemctl restart docker
  nvidia-ctk --version | head -1
  echo "ip_forward=$(cat /proc/sys/net/ipv4/ip_forward) (ma zostac 0)"
}

case "${1:-}" in
  system) etap_system ;;
  docker) etap_docker ;;
  gpu) etap_gpu ;;
  *) echo "Uzycie: $0 system|docker|gpu" >&2; exit 2 ;;
esac
