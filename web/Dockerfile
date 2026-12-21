# syntax=docker/dockerfile:1
# web: React UI, собранный один раз и раздаваемый nginx; /api проксируется в search-api (D-go6-2 A). Порт 8080, не root.
# Контекст сборки: корень репозитория (нужен config/web.yaml). docker compose build web
# Что попадает в контекст: web/Dockerfile.dockerignore (корневой .dockerignore не пускает web/ в Python-образы).

FROM node:26-alpine AS build
WORKDIR /app/web
COPY web/package.json web/package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci --no-audit --no-fund
COPY config/web.yaml /app/config/web.yaml
COPY web ./
# Build args WEB__<SECTION>__<KEY> не подключены: меняйте config/web.yaml или передайте env в `npm run build` локально.
RUN npm run build

FROM nginxinc/nginx-unprivileged:1.30-alpine
COPY web/nginx/default.conf /etc/nginx/conf.d/default.conf
COPY web/nginx/security-headers.conf /etc/nginx/security-headers.conf
COPY --from=build /app/web/dist /usr/share/nginx/html
EXPOSE 8080
HEALTHCHECK --interval=10s --timeout=3s --start-period=5s --retries=3 \
    CMD wget -q -O /dev/null http://127.0.0.1:8080/healthz || exit 1
