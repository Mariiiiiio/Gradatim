FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app
RUN useradd --system --uid 10001 --user-group --home-dir /app --no-create-home app

COPY requirements.txt .
RUN pip install -r requirements.txt

# Code stays root-owned and read-only to the app; only collected static files and ingest data are writable.
COPY . .
RUN mkdir -p staticfiles /data/ingest && chown app:app staticfiles /data/ingest

USER app
EXPOSE 8000
ENTRYPOINT ["sh", "docker/entrypoint.sh"]
CMD ["web"]
