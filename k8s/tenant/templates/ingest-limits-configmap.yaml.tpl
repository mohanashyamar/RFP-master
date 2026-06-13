apiVersion: v1
kind: ConfigMap
metadata:
  name: smartd-ingest-limits
data:
  INGEST_ORG_CHUNK_QUOTA: "5000000"
  INGEST_PARSE_MAX_SECTION_BYTES: "33554432"
  INGEST_PARSE_MAX_FILE_BYTES: "134217728"
