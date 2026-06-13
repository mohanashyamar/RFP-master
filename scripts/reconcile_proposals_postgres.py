import json, yaml
from pathlib import Path
from local_rag.design.compiler import compile_library
from local_rag.design.loader import load_library_design, load_platform_design
from local_rag.org.storage import resolve_project_org_context
from local_rag.project.loader import apply_project, load_manifest
from local_rag.workspace.loader import clear_workspace_cache, load_workspace, save_workspace
from local_rag.workspace.schema import WorkspaceManifest

org_id = "default"
project_id = "proposals"
clear_workspace_cache()
p = Path("projects/_workspace/workspace.yaml")
ws = WorkspaceManifest.from_dict(yaml.safe_load(p.read_text(encoding="utf-8")))
save_workspace(ws)
print("workspace nodes:", [(n.id, n.type, n.org_id, n.project_id) for n in ws.nodes])

lib = load_library_design(project_id, create_if_missing=True)
plat = load_platform_design(org_id=org_id)
manifest, issues = compile_library(lib, platform=plat, workspace=ws, org_id=org_id)
print("compile issues:", [i.message for i in issues if i.severity == "block"])
apply_project(manifest, sync_process_runtime=True)
oid, nid = resolve_project_org_context(project_id)
d = load_manifest(project_id).to_dict()
print("VERIFY org", oid, "embed", d["embedding"]["model"], "coll", d["index"].get("collection"))
