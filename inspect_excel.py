import pandas as pd, re

def friendly_column_names(headers):
    out = list(headers)
    q_idxs = [i for i, h in enumerate(headers) if re.search(r"\.1$", h)]
    a_idxs = [i for i, h in enumerate(headers) if re.search(r"\.2$", h)]
    if len(q_idxs) == 1: out[q_idxs[0]] = "Question"
    if len(a_idxs) == 1: out[a_idxs[0]] = "Answer"
    return out

_EMPTY = {"", "nan", "None", "NaN"}


def _cell_text(row, headers, header_name):
    if header_name not in headers:
        return None
    value = str(row[headers.index(header_name)]).strip()
    return None if value in _EMPTY else value


def _append_labeled(lines, label, value, max_len=None):
    if value is None:
        return
    text = value if max_len is None else value[:max_len]
    lines.append(f"{label}: {text}")


def _append_fallback_columns(lines, headers, row, anchor_header):
    for header, cell in zip(headers, row):
        if anchor_header and header == anchor_header:
            continue
        value = str(cell).strip()
        if value in _EMPTY or not header.strip():
            continue
        lines.append(f"{header}: {value[:400]}")


def row_to_rerank_text(sheet_name, headers, row, anchor_header=None):
    lines = [f"Sheet: {sheet_name}"]
    _append_labeled(lines, "ID", _cell_text(row, headers, anchor_header) if anchor_header else None)
    _append_labeled(lines, "Question", _cell_text(row, headers, "Question"), 600)
    _append_labeled(lines, "Answer", _cell_text(row, headers, "Answer"), 1000)
    if len(lines) <= 2 and "Question" not in headers:
        _append_fallback_columns(lines, headers, row, anchor_header)
    return "\n".join(lines)

# Simulate what both versions do with working version file headers
headers_working = ["#", "Question", "Vendor Response"]
row_working = ["1", "What security certifications does your company hold?",
               "We are ISO 27001 certified and SOC 2 Type II compliant."]
print("=== WORKING VERSION FILE ===")
print("Headers:", headers_working)
print("'Question' in headers:", "Question" in headers_working)
print("'Answer' in headers:", "Answer" in headers_working)
print()
print("rerank_text produced:")
print(row_to_rerank_text("Security & Compliance", headers_working, row_working, anchor_header="#"))
print()

# Simulate what the current version file headers look like (from Cursor doc)
# Sheet D from the RFP template
headers_current = ["Anchor", "Security/Risk Compliance", "Response"]
row_current = ["1.6", "Are you willing to show us your network, infrastructure, cyber posture?", "Yes"]
print("=== CURRENT VERSION FILE ===")
print("Headers:", headers_current)
print("'Question' in headers:", "Question" in headers_current)
print("'Answer' in headers:", "Answer" in headers_current)
print()
print("rerank_text produced:")
print(row_to_rerank_text("D. Security, Risk, Compliance", headers_current, row_current, anchor_header="Anchor"))
