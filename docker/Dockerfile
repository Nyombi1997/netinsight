FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
    git \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt /tmp/requirements.txt

RUN pip install --no-cache-dir -r /tmp/requirements.txt

RUN groupadd --gid 10001 portal && \
    useradd --uid 10001 --gid portal \
    --create-home portal

COPY --chown=portal:portal backend/ /app/

RUN chown portal:portal /app

USER portal

EXPOSE 8090

CMD ["sh", "/app/start.sh"]
