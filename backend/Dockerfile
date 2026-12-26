FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system --gid 10001 orbit \
    && useradd --system --uid 10001 --gid orbit --create-home --home-dir /home/orbit orbit

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY --chown=orbit:orbit . .
RUN chown orbit:orbit /app

USER orbit

EXPOSE 8000

CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]
