# Męczydupek – obraz bota i panelu administratora (ten sam obraz, inne polecenie). Konfiguracja i dane są w wolumenach.
FROM python:3.12.16-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    TZ=Europe/Warsaw

WORKDIR /app
COPY requirements.txt requirements-ai.txt requirements-panel.txt ./
# Gdy sieć albo antywirus skanuje HTTPS: docker build --secret id=ca,src=<certyfikat.pem> …
# (certyfikat działa tylko w trakcie instalacji i nie zostaje w obrazie).
RUN --mount=type=secret,id=ca,required=false \
    if [ -s /run/secrets/ca ]; then \
        cat /etc/ssl/certs/ca-certificates.crt /run/secrets/ca > /tmp/ca.pem && export PIP_CERT=/tmp/ca.pem; \
    fi; \
    pip install -r requirements.txt -r requirements-ai.txt -r requirements-panel.txt \
        && pip uninstall --yes --root-user-action=ignore pip; \
    status=$?; rm -f /tmp/ca.pem; exit $status
# (pip jest potrzebny tylko tutaj; w działającym bocie nie ma czym doinstalować obcego kodu)

COPY app ./app
COPY tools ./tools
COPY scripts ./scripts

RUN useradd --system --uid 10001 --no-create-home mdk \
    && mkdir -p /app/data /app/config \
    && chown mdk /app/data
USER mdk

HEALTHCHECK --interval=60s --timeout=10s --start-period=120s --retries=3 \
    CMD ["python", "-m", "app.healthcheck"]

CMD ["python", "-m", "app.main"]
