"""Source connectors stage files then run ``IngestPipeline``."""

from local_rag.ingest.connectors.local_folder import run_local_folder_connector, stage_folder_to_staging

__all__ = ["run_local_folder_connector", "stage_folder_to_staging"]
