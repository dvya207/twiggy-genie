FROM node:22-alpine AS frontend
WORKDIR /build
COPY package.json package-lock.json ./
RUN npm ci
COPY index.html vite.config.js ./
COPY src ./src
RUN npm run build

FROM python:3.13-slim AS runtime
ARG APP_UID=1000
ARG APP_GID=1000
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TWIGGY_DATA_DIR=/app/data \
    TWIGGY_DB_PATH=/var/lib/twiggy/twiggy.sqlite3
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY dataset.py main.py llm_agent.py remote_db.py docker_entrypoint.py ./
COPY --from=frontend /build/dist ./dist
RUN groupadd --gid ${APP_GID} twiggy && useradd --uid ${APP_UID} --gid twiggy --no-create-home --home-dir /app twiggy \
    && mkdir -p /var/lib/twiggy /app/data \
    && chown -R twiggy:twiggy /var/lib/twiggy /app
USER twiggy
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.getenv('PORT', '8000') + '/api/health', timeout=3)" || exit 1
ENTRYPOINT ["python", "/app/docker_entrypoint.py"]
CMD ["sh", "-c", "exec uvicorn main:app --host 0.0.0.0 --port \"${PORT:-8000}\" --proxy-headers --forwarded-allow-ips '*'"]
