FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /srv
RUN groupadd --system --gid 10001 rng && useradd --system --uid 10001 --gid rng --home-dir /srv --no-create-home --shell /usr/sbin/nologin rng
RUN pip install --no-cache-dir "fastapi>=0.115,<1" "uvicorn[standard]>=0.30,<1" "sqlalchemy>=2,<3" "cryptography>=43,<47" "psycopg[binary]>=3.2,<4"
COPY --chown=rng:rng services/mini_roulette_rng /srv/services/mini_roulette_rng
USER 10001:10001
EXPOSE 10000
CMD ["sh", "-c", "python -m services.mini_roulette_rng.migrations && exec uvicorn services.mini_roulette_rng.main:app --host 0.0.0.0 --port ${PORT:-10000}"]
