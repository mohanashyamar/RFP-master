# SmartD / RFP Knowledge Base — product UI (static) + nginx API proxy
FROM node:20-alpine AS build

WORKDIR /ui

COPY ui/package.json ui/package-lock.json ./
RUN npm ci --ignore-scripts

COPY ui/ ./
RUN npm run build

FROM nginx:1.27-alpine

RUN apk upgrade --no-cache \
    && apk add --no-cache gettext

COPY --from=build /ui/dist /usr/share/nginx/html
COPY docker/ui/nginx.conf.template /etc/nginx/templates/default.conf.template
COPY docker/ui/entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh \
    && rm -f /etc/nginx/conf.d/default.conf

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD wget -qO- http://127.0.0.1:8080/ >/dev/null || exit 1

ENTRYPOINT ["/entrypoint.sh"]
