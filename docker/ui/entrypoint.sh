#!/bin/sh
set -eu

export MAX_UPLOAD_SIZE_MB="${MAX_UPLOAD_SIZE_MB:-100}"
if [ -n "${SMARTD_API_KEY:-}" ]; then
  export API_KEY_PROXY_HEADER="proxy_set_header X-API-Key ${SMARTD_API_KEY};"
else
  export API_KEY_PROXY_HEADER="# X-API-Key not set (dev mode)"
fi

envsubst '${API_KEY_PROXY_HEADER} ${MAX_UPLOAD_SIZE_MB}' < /etc/nginx/templates/default.conf.template \
  > /etc/nginx/conf.d/default.conf

exec nginx -g 'daemon off;'
