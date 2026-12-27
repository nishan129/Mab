FROM python:3.11-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN groupadd --system --gid 10001 satapp \
    && useradd --system --uid 10001 --gid satapp --home-dir /app --no-create-home --shell /usr/sbin/nologin satapp

COPY pyproject.toml uv.lock README.md ./
RUN pip install --no-cache-dir uv==0.11.25 \
    && uv sync --frozen --no-dev --no-install-project
ENV PATH="/app/.venv/bin:${PATH}"

COPY --chown=satapp:satapp . .

USER 10001:10001
EXPOSE 10000

CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-10000} --no-access-log"]
