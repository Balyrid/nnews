ARG BASE_IMAGE=python:3.12-slim
FROM ${BASE_IMAGE}

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TZ=Europe/Istanbul \
    MODEL_CACHE_DIR=/app/data/models

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY config ./config

RUN useradd --create-home --uid 1000 radar && mkdir -p /app/data && chown radar /app/data
USER radar

EXPOSE 8000
CMD ["python", "-m", "app", "run"]
