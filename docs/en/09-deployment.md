# 9. Deployment

[Documentation index](../README.md) · Polish counterpart: [RUNBOOK.pl](../../RUNBOOK.pl.md) (section "Instalacja od zera")
· Day-to-day operations: [RUNBOOK](../../RUNBOOK.md)

AssPainer is two containers in one Docker Compose project, plus an optional third:

| Service | Image | Notes |
|---|---|---|
| `bot` | `meczydupek-bot:<version>`, built from this repository (`python:3.12-slim`) | non-root user (`MDK_UID`/`MDK_GID`, default 10001), read-only root filesystem, all capabilities dropped, `no-new-privileges`, `restart: unless-stopped`, healthcheck on a heartbeat file |
| `ollama` | `ollama/ollama` (pinned version), Compose profile `ai` | one GPU (`OLLAMA_GPU`), `OLLAMA_KEEP_ALIVE=20m`, one generation at a time, port not published |
| `panel` (optional) | same image as `bot`, Compose profile `panel` | [admin panel](11-admin-panel.md): hardened like the bot, no `.env`, `./config` and the documents folder read-write, port `127.0.0.1:8780` only |

Volumes: `./config` (read-only), `./data` (database, backups, exports, logs), the documents folder `MDK_DOCS`
(default `./dokumenty`, read-only for the bot), `./models` (Ollama models). No ports are published: the bot only makes outgoing
connections to `api.atlassian.com` and Discord. The optional panel publishes `127.0.0.1:8780` only.

Two installation paths are included: plain **Linux**, and **Windows with WSL2** (which is how we run it ourselves).

## A. Linux server

Requirements: Docker Engine with the Compose plugin; for AI, an NVIDIA driver and the NVIDIA Container Toolkit.

```bash
sudo mkdir -p /opt/meczydupek && cd /opt/meczydupek
# copy the repository (or a deployment package from scripts/paczka.py) here, with config/config.yaml filled in
sudo bash deploy/instaluj.sh        # system user, folders, .env with MDK_UID/MDK_GID/MDK_DOCS, permissions
sudo nano .env                      # JIRA_TOKEN and DISCORD_TOKEN – type them yourself
sudo docker compose up -d --build   # or: --profile ai up -d --build
sudo docker compose logs -f bot     # expect "Jira: projekt PROJ, elementów: …"
```

`deploy/instaluj.sh` is safe to re-run and deletes nothing. It does not touch other containers, drivers or GPUs.

## B. Windows server with WSL2

The bot gets its **own WSL2 distribution** (Ubuntu 24.04 with Docker Engine), independent of other distributions and
programs on the machine. Docker Desktop is not needed.

In PowerShell, on the Windows account that will run the bot:

```powershell
wsl --install Ubuntu-24.04 --name meczydupek --location C:\meczydupek_EXE\wsl --no-launch
wsl -d meczydupek -u root -- bash /mnt/c/meczydupek_EXE/deploy/wsl_przygotuj.sh system
wsl --terminate meczydupek
wsl -d meczydupek -u root -- bash /mnt/c/meczydupek_EXE/deploy/wsl_przygotuj.sh docker
wsl -d meczydupek -u root -- bash /mnt/c/meczydupek_EXE/deploy/wsl_przygotuj.sh gpu      # for AI
powershell -ExecutionPolicy Bypass -File C:\meczydupek_EXE\deploy\windows_autostart.ps1   # one UAC prompt
```

What this does:

- `system`: `/etc/wsl.conf` (systemd on, no Windows interop), updates, the `meczydupek` system user (uid 10001), data in
  `/var/lib/meczydupek`.
- `docker`: Docker Engine and Compose from download.docker.com, with Docker's own network turned off (the WSL network
  is shared by all distributions, so containers use the host network; no bridge, no firewall or forwarding changes).
- `gpu`: NVIDIA Container Toolkit.
- `windows_autostart.ps1`: a Task Scheduler task that starts the distribution at boot and every 5 minutes keeps it
  running, without a stored password. Inside, systemd starts Docker and Docker starts the containers.
- `deploy/docker-compose.override.wsl.yml` – copy it to `docker-compose.override.yml`: host network, data and models on
  the Linux disk, Ollama only on `127.0.0.1:11435`. Then set `ai.ollama_url: "http://127.0.0.1:11435"`.

Every bot command on such a server is run with a prefix, one command at a time:

```powershell
wsl -d meczydupek -u root --cd C:\meczydupek_EXE -- docker compose --profile ai ps
```

Running plain `wsl -d meczydupek` without a command starts Ubuntu's first-run user setup – press Ctrl+C and do not
create a user. Never use `wsl --shutdown` (stops every distribution on the machine) or `wsl --unregister meczydupek`
(deletes the bot's system with its data).

Start and stop for non-technical admins: `START_BOT--en.bat` and `STOP_BOT--en.bat` (double click), with step-by-step
notes in [START_STOP_GUIDE--en.txt](../../START_STOP_GUIDE--en.txt). The Polish versions end with `--pl`. If the
[admin panel](11-admin-panel.md) is running, START also puts a shortcut to it on the desktop (`deploy/skrot_panelu.ps1`).

## AI models

```bash
docker compose --profile ai up -d ollama
docker compose exec ollama ollama pull SpeakLeash/bielik-11b-v3.1-instruct:Q8_0
docker compose exec ollama ollama pull bge-m3
docker compose exec bot python -m app.ai.assistant --indeksuj
```

Set `ai.enabled: true` and restart the bot. Choosing a model for your GPU: [AI knowledge base](08-ai-knowledge-base.md#models-and-hardware).

## Deployment package

On the admin's computer, `python scripts/paczka.py` builds `dist/meczydupek_<date>.zip` with only what the server needs
(no secrets). On the server: back up `config/config.yaml`, unpack over the bot folder (`.env`,
`docker-compose.override.yml`, the documents folder and the data are not in the package, so they stay), compare the
config, then:

```bash
docker compose build bot
docker compose --profile ai up -d
docker compose --profile panel up -d panel   # only if you use the admin panel (same image)
docker compose logs --since 5m bot
```

`/admin-status` shows the new version on its first line. **Rollback:** put the previous image tag in
`docker-compose.yml` (e.g. `meczydupek-bot:0.5.0`) and `docker compose up -d bot` – the old image is still there. Restore the
config backup first if you have added keys the older version does not know.

## Networks that inspect HTTPS

If a proxy or an antivirus re-signs HTTPS, you will see `CERTIFICATE_VERIFY_FAILED`. Do not turn verification off.

1. Get the proxy's root certificate (PEM) and save it as `config/proxy.pem`.
2. Build with it: `docker build --secret id=ca,src=config/proxy.pem -t meczydupek-bot:<version> .` (on the Windows + WSL2 setup
   above add `--network host`)
3. Run with it: `cat /etc/ssl/certs/ca-certificates.crt config/proxy.pem > config/ca.pem`, add
   `SSL_CERT_FILE=/app/config/ca.pem` to `.env`, then `docker compose up -d --force-recreate bot`.

## Sizing

- **Bot only:** any small always-on machine or VM with Docker. CPU and memory needs are modest; the database is a few
  megabytes.
- **With AI:** the GPU memory decides the model size (Q4_K_M of the default model needs about 7 GB plus room for the
  context; Q8_0 about 12 GB). Disk: about 13 GB for the default models.
- One bot instance per Discord token – never run a second copy with the same token (for example on a laptop for tests).

## Help with setup

If you want this running in your team without doing it yourself, we can help: Jira structure, service account,
Discord bot, server, plan import and reminder tuning. Open an issue in the repository.
