FROM python:3.12-slim AS base

# Prevent Python from writing .pyc files and buffering stdout -- we want
# logs to show up immediately in `docker logs` / platform log viewers.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Install dependencies first so this layer is cached across code changes.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app

# Run as a non-root user.
RUN useradd --create-home --shell /bin/bash appuser
USER appuser

EXPOSE 8000

# Railway/Render inject $PORT; default to 8000 for plain `docker run`.
ENV PORT=8000

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT}"]
