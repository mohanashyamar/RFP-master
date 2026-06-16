apiVersion: apps/v1
kind: Deployment
metadata:
  name: smartd-ingest-worker
  labels:
    smartd.io/org-id: "${ORG_ID}"
spec:
  replicas: 0
  selector:
    matchLabels:
      app: smartd-ingest-worker
      smartd.io/org-id: "${ORG_ID}"
  template:
    metadata:
      labels:
        app: smartd-ingest-worker
        smartd.io/org-id: "${ORG_ID}"
    spec:
      automountServiceAccountToken: false
      securityContext:
        runAsNonRoot: true
        runAsUser: 10001
        runAsGroup: 10001
        fsGroup: 10001
      volumes:
        - name: tmp
          emptyDir:
            sizeLimit: 256Mi
        - name: app-logs
          emptyDir:
            sizeLimit: 1Gi
      containers:
        - name: ingest-worker
          image: smartd-api-cpu:local
          imagePullPolicy: Always
          command: ["python", "-m", "api.workers.ingest_worker"]
          securityContext:
            allowPrivilegeEscalation: false
            readOnlyRootFilesystem: true
            capabilities:
              drop: ["ALL"]
          volumeMounts:
            - name: tmp
              mountPath: /tmp
            - name: app-logs
              mountPath: /app/logs
          resources:
            requests:
              cpu: "250m"
              memory: "512Mi"
              ephemeral-storage: "1Gi"
            limits:
              cpu: "2"
              memory: "8Gi"
          envFrom:
            - configMapRef:
                name: smartd-bm25-config
            - configMapRef:
                name: smartd-ingest-limits
          env:
            - name: TENANT_NAMESPACE
              value: "${ORG_ID}"
            - name: REDIS_URL
              value: redis://redis.${PLATFORM_NS}.svc.cluster.local:6379/0
            - name: INGEST_QUEUE_ENABLED
              value: "1"
            - name: CHROMA_HOST
              value: ${CHROMA_HOST}
            - name: CHROMA_PORT
              value: "8000"
            - name: MODEL_SERVER_EMBED_HOST
              value: bge.${PLATFORM_NS}.svc.cluster.local
            - name: MODEL_SERVER_EMBED_PORT
              value: "8002"
            - name: MODEL_SERVER_RERANK_HOST
              value: bge.${PLATFORM_NS}.svc.cluster.local
            - name: MODEL_SERVER_RERANK_PORT
              value: "8002"
            - name: HF_OFFLINE
              value: "true"
            - name: PROJECT_STORE
              value: postgres
            - name: DATABASE_URL
              valueFrom:
                secretKeyRef:
                  name: smartd-identity
                  key: DATABASE_URL
            - name: PGVECTOR_DSN
              valueFrom:
                secretKeyRef:
                  name: smartd-identity
                  key: PGVECTOR_DSN
            - name: JWT_SECRET_KEY
              valueFrom:
                secretKeyRef:
                  name: smartd-identity
                  key: JWT_SECRET_KEY
            - name: SMARTD_API_KEYS
              valueFrom:
                secretKeyRef:
                  name: smartd-identity
                  key: SMARTD_API_KEYS
          livenessProbe:
            httpGet:
              path: /health
              port: 8001
            initialDelaySeconds: 30
            periodSeconds: 15
