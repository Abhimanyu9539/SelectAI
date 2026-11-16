# The backend image. The API, the Celery worker and beat all run from it; docker-compose.yml gives each its command.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1
WORKDIR /app
COPY . .
RUN pip install --no-cache-dir . && chmod +x docker-entrypoint.sh

ENTRYPOINT ["./docker-entrypoint.sh"]
