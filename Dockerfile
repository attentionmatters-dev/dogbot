# DogBot chat API image (story 5.2, ADR-007). Built, tested and published by
# .github/workflows/image.yml; fruehlux runs it (docs/deployment/requirements.md).
# The base image is pinned by digest; Dependabot keeps it current.
# Runs as non-root on a read-only root file system and contains no keys:
# OPENAI_API_KEY arrives as an environment variable at runtime.

FROM python:3.13-slim@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f AS build
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
RUN pip install --no-cache-dir uv==0.11.32
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-dev --no-install-project

FROM python:3.13-slim@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f
ENV PATH=/app/.venv/bin:$PATH PYTHONPATH=/app/app PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
# The running application needs no package installer.
RUN python -m pip uninstall --yes --quiet --root-user-action=ignore pip
WORKDIR /app
COPY --from=build /app/.venv /app/.venv
# The application reads knowledge/ next to app/ (app/dogbot/knowledge.py).
COPY app/dogbot /app/app/dogbot
COPY knowledge /app/knowledge
RUN python -m compileall -q /app/app
# The commit this image is built from, answered at /version (fruehlux ADR-0025).
ARG APP_COMMIT=unknown
ENV APP_COMMIT=$APP_COMMIT
USER 10001:10001
EXPOSE 8000
CMD ["uvicorn", "dogbot.api:app", "--host", "0.0.0.0", "--port", "8000", "--no-server-header"]
