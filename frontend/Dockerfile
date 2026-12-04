# syntax=docker/dockerfile:1
# The caddy service: Caddy serving the built SPA (ADR-0005). The Caddyfile is mounted from
# infra/caddy/ by the compose file.

FROM node:24-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci --no-audit --no-fund
COPY . .
RUN npm run build

FROM caddy:2-alpine AS runtime
COPY --from=build /app/dist /srv
