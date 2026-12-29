# Three stages:
#   base     Python + the app's dependencies
#   test     base + pytest and the tests   (only built when asked for)
#   runtime  base + the app code           (the default, and what gets deployed)

# ---------- base ----------
FROM python:3.13-slim AS base

# Don't write .pyc files; print logs immediately instead of buffering them.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Copy only the requirements first. Docker caches each step, so dependencies are
# reinstalled only when this file changes, not on every code change.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# ---------- test ----------
FROM base AS test
COPY requirements-dev.txt .
RUN pip install --no-cache-dir -r requirements-dev.txt
COPY main.py ai.py engine.py models.py database.py seed_db.py schema.sql cards_seed.json ./
COPY test_*.py ./
CMD ["python", "-m", "pytest", "-v", "-p", "no:cacheprovider"]

# ---------- runtime ----------
FROM base AS runtime
COPY main.py ai.py engine.py models.py database.py seed_db.py schema.sql cards_seed.json ./

# Containers run as root by default. Use an unprivileged user instead, so a bug
# in the app gives an attacker as little as possible.
RUN useradd --system --no-create-home app
USER app

# Documentation only; it doesn't publish the port.
EXPOSE 8000

# 0.0.0.0 accepts connections from outside the container (127.0.0.1 would not).
# Hosts such as Render choose the port with $PORT; the default is 8000.
# `exec` makes uvicorn the main process, so it receives the stop signal and can
# shut down cleanly.
CMD ["sh", "-c", "exec uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000}"]
