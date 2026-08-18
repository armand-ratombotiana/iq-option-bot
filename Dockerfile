FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TZ=UTC \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# NOTE: apt repositories may be blocked by the egress firewall on the deploy
# host; python:3.11-slim already includes ca-certificates, so pip install works.
# Timezone data is omitted; container runs in UTC (TZ env default).

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

ENV MODE=docker \
    CONFIG_FILE=config-test.ini \
    REPORT_DIR=/app/REPORTING \
    LOG_DIR=/app/Logging

RUN mkdir -p /app/REPORTING /app/Logging && chown -R 1000:1000 /app
USER 1000:1000

HEALTHCHECK --interval=60s --timeout=10s --start-period=90s --retries=3 \
    CMD ["python", "/app/healthcheck.py"]

CMD ["python", "ATTACK_THE_MARKET.py"]
