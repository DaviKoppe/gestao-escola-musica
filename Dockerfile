FROM node:24-bookworm-slim AS frontend
WORKDIR /frontend
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/index.html frontend/vite.config.js ./
COPY frontend/public/ public/
COPY frontend/src/ src/
RUN npm run build

FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 AIDEAL_ENV=production
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/manage.py ./
COPY backend/config/ config/
COPY backend/core/ core/
COPY start.sh ./
# Chave efêmera só para collectstatic. O build não precisa de banco nem de segredos.
RUN SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(64))')" \
    ALLOWED_HOSTS=build.invalid python manage.py collectstatic --noinput --verbosity 0
COPY --from=frontend /frontend/dist/ ./ui/
USER 10001:10001
CMD ["sh", "start.sh"]
