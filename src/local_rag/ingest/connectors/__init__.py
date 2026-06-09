"""Source connectors stage files then run ``IngestPipeline``."""

from local_rag.ingest.connectors.local_folder import run_local_folder_connector, stage_folder_to_staging
from local_rag.ingest.connectors.s3_bucket import run_s3_bucket_connector

__all__ = ["run_local_folder_connector", "run_s3_bucket_connector", "stage_folder_to_staging"]
