# Hors ligne, une base locale préinstallée peut remplacer dependencies.
ARG PORTAL_BASE=dependencies
FROM python:3.13-slim AS dependencies

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app

RUN apt-get update && \
    apt-get install -y --no-install-recommends git ca-certificates && \
    rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt backend/requirements.lock /tmp/
RUN pip install --no-cache-dir -r /tmp/requirements.txt -c /tmp/requirements.lock
RUN groupadd --gid 10001 portal && \
    useradd --uid 10001 --gid portal --create-home portal && \
    chown portal:portal /app

FROM ${PORTAL_BASE} AS application
WORKDIR /app
COPY --chown=portal:portal backend/ /app/
USER portal
RUN pip check && pip freeze | diff - /app/requirements.lock
EXPOSE 8090
CMD ["sh", "/app/start.sh"]
