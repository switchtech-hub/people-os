# Railway builds this rather than guessing.
#
# Its automatic builders have guessed wrong twice: Nixpacks installed nothing
# because our pinned lists live in requirements/ rather than requirements.txt,
# and Railpack copied only requirements.txt into the install layer, so the
# -r indirection pointed at a file that was not there. Railpack also chose
# Python 3.13 while everything else here is 3.12, and planned no collectstatic
# step at all - which would have started a container that failed on the first
# page that rendered a {% static %} tag.
#
# An explicit image costs a few lines and removes the whole class of problem.

FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Dependencies first, so a code change does not reinstall them.
# psycopg[binary] ships its own libpq, so there is no build toolchain here.
COPY requirements/ requirements/
RUN pip install --no-cache-dir -r requirements/common.pip

COPY . .

# Static files are baked into the image. The values below exist for the length
# of this one command: settings refuse to import without them, but collectstatic
# touches neither the database nor the signing key. The key is generated on the
# spot and the database is sqlite so that nothing here resembles a credential.
RUN SECRET_KEY=$(python -c 'import secrets; print(secrets.token_urlsafe(32))') \
    DATABASE_URL=sqlite:///build-only.sqlite3 \
    DJANGO_ENV=production \
    ALLOWED_HOSTS=localhost \
    python manage.py collectstatic --noinput \
 && rm -f build-only.sqlite3

# Nothing here needs root.
RUN useradd --system --create-home --uid 10001 appuser \
 && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

CMD ["sh", "-c", "python manage.py migrate --noinput && exec gunicorn peopleos.wsgi:application --bind 0.0.0.0:${PORT:-8000} --workers 3 --timeout 60 --access-logfile - --error-logfile -"]
