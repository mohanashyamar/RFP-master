#!/bin/sh
set -eu

export SMARTD_API_KEY="${SMARTD_API_KEY:-}"
export MAX_UPLOAD_SIZE_MB="${MAX_UPLOAD_SIZE_MB:-100}"

envsubst '${SMARTD_API_KEY} ${MAX_UPLOAD_SIZE_MB}' < /etc/nginx/templates/default.conf.template \
  > /etc/nginx/conf.d/default.conf

exec nginx -g 'daemon off;'
