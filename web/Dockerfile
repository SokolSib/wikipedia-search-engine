# syntax=docker/dockerfile:1
# web: the React UI built once, served by nginx with /api proxied to search-api (D-go6-2 A). Port 8080, non-root.
# Build context: repository root (needs config/web.yaml). docker compose build web
# What goes into the context: web/Dockerfile.dockerignore (the root .dockerignore keeps web/ out of Python images).

FROM node:26-alpine AS build
WORKDIR /app/web
COPY web/package.json web/package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci --no-audit --no-fund
COPY config/web.yaml /app/config/web.yaml
COPY web ./
# WEB__<SECTION>__<KEY> build args are not wired: change config/web.yaml, or pass env to `npm run build` locally.
RUN npm run build

FROM nginxinc/nginx-unprivileged:1.30-alpine
COPY web/nginx/default.conf /etc/nginx/conf.d/default.conf
COPY web/nginx/security-headers.conf /etc/nginx/security-headers.conf
COPY --from=build /app/web/dist /usr/share/nginx/html
EXPOSE 8080
HEALTHCHECK --interval=10s --timeout=3s --start-period=5s --retries=3 \
    CMD wget -q -O /dev/null http://127.0.0.1:8080/healthz || exit 1
