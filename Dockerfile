FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    UV_PROJECT_ENVIRONMENT=/venv \
    UV_COMPILE_BYTECODE=1 \
    PATH=/venv/bin:$PATH \
    PORT=5000

WORKDIR /app

COPY --from=ghcr.io/astral-sh/uv:0.13.4 /uv /usr/local/bin/uv
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-cache

COPY . .
# The settings only need DATABASE_URL to be present to pick production mode; nothing connects during the build
RUN DATABASE_URL=postgres://build/build python manage.py collectstatic --noinput

EXPOSE 5000
CMD ["gunicorn", "forum2.wsgi", "-t", "36000", "--log-file", "-"]
