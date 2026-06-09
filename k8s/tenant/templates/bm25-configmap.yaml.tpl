apiVersion: v1
kind: ConfigMap
metadata:
  name: smartd-bm25-config
data:
  BM25_STORAGE_BACKEND: s3
  BM25_BUCKET_NAME: smartd-bm25
