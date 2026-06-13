# SmartD / RAG Studio — product UI (static) + nginx API proxy
FROM node:20-alpine AS build

ARG VITE_API_BASE_URL=
ENV VITE_API_BASE_URL=$VITE_API_BASE_URL

WORKDIR /ui
COPY ui/package.json ui/package-lock.json ./
RUN npm ci --ignore-scripts

COPY ui/ ./
RUN npm run build

FROM nginx:1.27-alpine

RUN apk upgrade --no-cache \
    && apk add --no-cache gettext \
    && deluser nginx 2>/dev/null || true \
    && addgroup -g 10001 -S app \
    && adduser -u 10001 -G app -S app -h /var/cache/nginx -s /sbin/nologin \
    && mkdir -p /var/cache/nginx /var/run/nginx \
    && chown -R app:app /var/cache/nginx /var/log/nginx /var/run/nginx /etc/nginx/conf.d

COPY --from=build /ui/dist /usr/share/nginx/html
COPY docker/ui/nginx.conf.template /etc/nginx/templates/default.conf.template
COPY docker/ui/entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh \
    && rm -f /etc/nginx/conf.d/default.conf \
    && chown -R app:app /usr/share/nginx/html /etc/nginx/templates

USER 10001

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD wget -qO- http://127.0.0.1:8080/ >/dev/null || exit 1

ENTRYPOINT ["/entrypoint.sh"]
