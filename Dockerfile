# Python 3.14 — match bengal-chirp / chirp-ui requirement
FROM python:3.14-slim-bookworm

WORKDIR /app

RUN pip install --no-cache-dir uv

COPY pyproject.toml README.md ./
COPY src ./src

RUN uv pip install --system .

ENV PYTHONUNBUFFERED=1
ENV CHIRP_ENV=production
ENV DEBUG=false
ENV SQLITE_PATH=/data/pokedex.db

VOLUME ["/data"]

EXPOSE 8000

CMD ["python", "-m", "chirp_demo_pokedex"]
