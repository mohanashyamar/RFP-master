apiVersion: keda.sh/v1alpha1
kind: ScaledObject
metadata:
  name: ingest-worker-scaler
  labels:
    smartd.io/org-id: "${ORG_ID}"
spec:
  scaleTargetRef:
    name: smartd-ingest-worker
  minReplicaCount: 0
  maxReplicaCount: 20
  triggers:
    - type: redis
      metadata:
        address: redis.${PLATFORM_NS}.svc.cluster.local:6379
        databaseIndex: "0"
        listName: ${ORG_QUEUE_KEY}
        listLength: "5"
