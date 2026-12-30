FROM python:3.11-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    SIGNALFORGE_CLOUD_HOSTED=true \
    SIGNALFORGE_DEPLOY_ENV=cloud

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 8000

# Set WORKER_MODE=api on web containers and WORKER_MODE=worker with command `python worker.py`
# on the dedicated 24/7 background worker container.
CMD ["sh", "-c", "if [ \"$WORKER_MODE\" = \"worker\" ]; then exec python worker.py; else exec uvicorn server:app --host 0.0.0.0 --port ${PORT:-8000}; fi"]
