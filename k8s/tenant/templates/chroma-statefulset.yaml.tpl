apiVersion: v1
kind: Service
metadata:
  name: chroma
  labels:
    smartd.io/org-id: "${ORG_ID}"
spec:
  clusterIP: None
  selector:
    app: chroma
    smartd.io/org-id: "${ORG_ID}"
  ports:
    - port: 8000
      targetPort: 8000
---
apiVersion: apps/v1
kind: StatefulSet
metadata:
  name: chroma
  labels:
    smartd.io/org-id: "${ORG_ID}"
spec:
  serviceName: chroma
  replicas: 1
  selector:
    matchLabels:
      app: chroma
      smartd.io/org-id: "${ORG_ID}"
  template:
    metadata:
      labels:
        app: chroma
        smartd.io/org-id: "${ORG_ID}"
    spec:
      automountServiceAccountToken: false
      securityContext:
        runAsNonRoot: true
        runAsUser: 1000
        runAsGroup: 1000
        fsGroup: 1000
      volumes:
        - name: tmp
          emptyDir:
            sizeLimit: 256Mi
      containers:
        - name: chroma
          image: chromadb/chroma:1.5.9
          imagePullPolicy: Always
          securityContext:
            allowPrivilegeEscalation: false
            readOnlyRootFilesystem: true
            capabilities:
              drop: ["ALL"]
          volumeMounts:
            - name: tmp
              mountPath: /tmp
            - name: chroma-data
              mountPath: /chroma/chroma
          ports:
            - containerPort: 8000
          env:
            - name: TENANT_NAMESPACE
              value: "${ORG_ID}"
            - name: IS_PERSISTENT
              value: "TRUE"
            - name: PERSIST_DIRECTORY
              value: /chroma/chroma
          resources:
            requests:
              cpu: "500m"
              memory: "2Gi"
              ephemeral-storage: "1Gi"
            limits:
              cpu: "2"
              memory: "4Gi"
  volumeClaimTemplates:
    - metadata:
        name: chroma-data
      spec:
        accessModes: ["ReadWriteOnce"]
        resources:
          requests:
            storage: 10Gi
