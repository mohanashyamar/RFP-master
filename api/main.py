"""

api/main.py

-----------

FastAPI application entry-point for the SmartD API.

Run with: uvicorn api.main:app --host 0.0.0.0 --port 8000

"""



from __future__ import annotations

from local_rag.branding import app_display_name



import sys

from pathlib import Path



_ROOT = Path(__file__).resolve().parent.parent

if str(_ROOT) not in sys.path:

    sys.path.insert(0, str(_ROOT))

if str(_ROOT / "src") not in sys.path:

    sys.path.insert(0, str(_ROOT / "src"))


from api.migration_boot import migrate_before_import

migrate_before_import(_ROOT)

from local_rag.adapters.fastapi.factory import create_api_app

from api.routes import (

    admin_audit,

    admin_diagnostics,

    admin_keys,

    admin_ops,

    admin_organizations,

    admin_vector_db,

    auth,

    auth_trial,

    auth_invitations,
    auth_self_service,
    auth_mfa,
    auth_sessions,
    auth_workspace,

    config,

    dev_stack,

    environment,

    database_migration,

    feedback,

    generate,

    health,

    logs,

    organizations,

    mcp_config,

    model_catalog,

    org_model_catalog,

    org_vector_db,

    org_rate_limits,

    org_api_keys,

    org_my_api_keys,

    org_ingest_config,

    org_webhook_config,

    org_feature_flags,

    org_security_config,

    org_connector_catalog,

    org_sso_config,

    org_bm25_config,

    org_telemetry_config,

    org_retrieval_config,

    org_prompt_config,

    org_custom_roles,

    org_audit_retention,

    org_audit_events,

    auth_sso,

    auth_social,
    auth_passwordless,
    auth_passkeys,
    auth_account,

    org_invitations,

    org_query,

    org_ingest_ops,

    project_ingest,

    project_connectors,
    project_agentic,
    project_eval,

    project_query,

    project_runtime,

    projects,

    workspace,

    builder,

    providers,

    search,

    templates,

    citation_preview,

    openai_compat,

    v1,

)

from api.ingest_threads import join_active_ingest_threads

from local_rag.db.audit import shutdown_audit_worker
from local_rag.db.audit_retention_scheduler import (
    start_audit_retention_scheduler,
    shutdown_audit_retention_scheduler,
)

from api.services.org_runtime import shutdown_org_registry

from api.services.project_runtime import shutdown_project_registry


def _on_startup() -> None:
    from local_rag.runtime.model_download_guard import enforce_model_download_policy

    enforce_model_download_policy()
    start_audit_retention_scheduler()
    from api.services.demo_workspace import schedule_demo_workspace_seed

    schedule_demo_workspace_seed()

from local_rag.logger import log





def _shutdown_runtimes() -> None:

    log.info("Runtime shutdown initiated")

    shutdown_audit_retention_scheduler()

    join_active_ingest_threads()

    shutdown_audit_worker()

    shutdown_org_registry()

    shutdown_project_registry()

    log.info("Runtime shutdown complete")



app = create_api_app(

    title=f"{app_display_name()} API",

    description=(

        "Hybrid RAG retrieval pipeline (Chroma dense + BM25 sparse + CrossEncoder rerank) "

        f"for {app_display_name()} knowledge bases. Returns ranked knowledge-base chunks; answer synthesis "

        "is delegated to the caller's LLM."

    ),

    version="1.0.0",

    routers=[

        auth.router,

        auth_trial.router,

        v1.router,

        health.router,

        feedback.router,

        search.router,

        config.router,

        dev_stack.router,

        generate.router,

        logs.router,

        projects.router,

        workspace.router,

        builder.router,

        environment.router,

        database_migration.router,

        providers.router,

        templates.router,

        model_catalog.admin_router,

        model_catalog.public_router,

        org_model_catalog.router,

        org_vector_db.router,

        org_rate_limits.router,

        org_rate_limits.admin_router,

        org_api_keys.router,

        org_my_api_keys.router,

        org_ingest_config.router,

        org_ingest_config.admin_router,

        org_webhook_config.router,

        org_feature_flags.router,

        org_security_config.router,

        org_security_config.admin_router,

        org_connector_catalog.router,

        org_sso_config.router,

        org_bm25_config.router,

        org_bm25_config.admin_router,

        org_telemetry_config.router,

        org_retrieval_config.router,

        org_prompt_config.router,

        org_custom_roles.router,

        org_audit_retention.router,

        org_audit_retention.admin_router,

        org_audit_events.router,

        auth_sso.router,

        auth_social.router,

        auth_invitations.router,
        auth_self_service.router,
        auth_mfa.router,
        auth_sessions.router,
        auth_workspace.router,
        auth_passwordless.router,
        auth_passkeys.router,
        auth_account.router,

        org_invitations.router,

        project_runtime.router,

        project_connectors.router,

        project_agentic.router,

        project_eval.router,

        project_query.router,

        project_ingest.router,

        organizations.router,

        mcp_config.router,

        org_query.router,

        org_ingest_ops.router,

        admin_diagnostics.router,

        admin_audit.router,

        admin_keys.router,

        admin_ops.router,

        admin_organizations.router,

        admin_vector_db.router,

        citation_preview.router,

        openai_compat.router,

    ],

    on_shutdown=_shutdown_runtimes,

    on_startup=_on_startup,

)


