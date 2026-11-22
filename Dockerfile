# Optional: production-like container (Gunicorn). The AWS deployment itself runs
# directly on EC2 with Nginx + systemd; this is for local testing with docker compose.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    FLASK_CONFIG=production GUNICORN_BIND=0.0.0.0:8000 PROXY_COUNT=1

WORKDIR /app
RUN useradd --system --uid 10001 appuser
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
COPY config.py wsgi.py run.py gunicorn.conf.py ./
USER appuser
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8000/health')"
CMD ["gunicorn", "-c", "gunicorn.conf.py", "wsgi:app"]
