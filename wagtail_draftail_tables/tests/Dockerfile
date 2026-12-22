FROM python:3.14-slim-trixie

# Another version can be tried with `--build-arg WAGTAIL_VERSION=…`.
ARG WAGTAIL_VERSION=7.3.4
RUN pip install --no-cache-dir "wagtail==${WAGTAIL_VERSION}"

# The package folder is mounted read-only in /src/wagtail_draftail_tables.
ENV PYTHONPATH=/src \
    DJANGO_SETTINGS_MODULE=wagtail_draftail_tables.tests.settings \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
WORKDIR /src
USER 1000:1000
