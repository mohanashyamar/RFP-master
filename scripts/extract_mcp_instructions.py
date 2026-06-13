from pathlib import Path
import re

text = Path("mcp_server/server.py").read_text(encoding="utf-8")
m = re.search(r'instructions="""(.*?)"""', text, re.DOTALL)
out = Path("services/mcp_gateway/prompts/mcp_instructions.md")
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(m.group(1).strip() + "\n", encoding="utf-8")
print("wrote", out, "chars", len(m.group(1)))
