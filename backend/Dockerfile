FROM python:3.12.14-slim

COPY --from=ghcr.io/astral-sh/uv:0.12.5 /uv /usr/local/bin/uv
ENV UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/venv PATH=/venv/bin:$PATH \
    EMBEDDING_CACHE=/models PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1

WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-group parser --no-cache

# The embedding model is part of the image, so nothing is downloaded when the app starts.
COPY statesync/__init__.py statesync/embeddings.py statesync/
RUN python -c "from statesync.embeddings import _model; _model()" && chmod -R a+rX /models

COPY . .

# /data holds the key that encrypts database passwords (settings.secret_key).
RUN useradd --system --uid 10001 statesync && mkdir /data && chown statesync /data
USER statesync
VOLUME /data
EXPOSE 8000
HEALTHCHECK --interval=5s --timeout=5s --retries=12 --start-period=20s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/api/health')"
CMD ["uvicorn", "statesync.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
