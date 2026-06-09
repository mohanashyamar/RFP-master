#!/bin/sh
set -eu

export MAX_UPLOAD_SIZE_MB="${MAX_UPLOAD_SIZE_MB:-100}"
# Browser UI authenticates with JWT; never inject X-API-Key on /api proxy paths.
export API_KEY_PROXY_HEADER="# Browser auth uses Authorization Bearer"

envsubst '${API_KEY_PROXY_HEADER} ${MAX_UPLOAD_SIZE_MB}' < /etc/nginx/templates/default.conf.template \
  > /etc/nginx/conf.d/default.conf

exec nginx -g 'daemon off;'
