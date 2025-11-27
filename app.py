# app.py
import streamlit as st
import pandas as pd
import json
from io import StringIO
from typing import Any, List, Dict, Tuple

st.set_page_config(page_title="CSV/JSON → TOON Converter", layout="wide")

st.title("CSV / JSON → TOON Converter")
st.markdown("Upload a CSV or JSON file and get a TOON-encoded text file. Based on the TOON spec and examples.")

####################################
# Utility: TOON encoder (JSON -> TOON)
####################################
def _indent(level: int) -> str:
    return "  " * level


def is_uniform_object_array(arr: List[Any]) -> Tuple[bool, List[str]]:
    """Return (is_uniform, fields_list) if arr is list of dicts with same keys."""
    if not isinstance(arr, list) or len(arr) == 0:
        return False, []
    for item in arr:
        if not isinstance(item, dict):
            return False, []
    # get keys of first
    first_keys = list(arr[0].keys())
    for item in arr:
        if list(item.keys()) != first_keys:
            return False, []
    return True, first_keys


def _primitive_to_toon_value(v: Any) -> str:
    # Minimal quoting rules: if string contains comma/newline/colon/brace/bracket/leading/trailing space, quote
    if isinstance(v, bool):
        return "true" if v else "false"
    if v is None:
        return "null"
    if isinstance(v, (int, float)):
        # keep numbers raw
        return str(v)
    s = str(v)
    # decide if quoting is needed
    special = [",", "\n", "{", "}", "[", "]", ":"]
    if any(ch in s for ch in special) or s.strip() != s or s == "":
        # use JSON-style quoting for safety
        return json.dumps(s)
    return s


def json_to_toon(obj: Any, key_name: str = None, level: int = 0) -> str:
    """Convert Python object (parsed from JSON) to TOON text."""
    out_lines: List[str] = []
    indent = _indent(level)
    prefix = f"{indent}{key_name}:" if key_name is not None else indent

    if isinstance(obj, dict):
        # object: list keys with indentation
        if key_name is not None:
            out_lines.append(f"{prefix}")
        for k, v in obj.items():
            # recursion
            out_lines.append(json_to_toon(v, key_name=k, level=level + (1 if key_name is not None else 0)))
        return "\n".join(out_lines)

    if isinstance(obj, list):
        # arrays: primitives, uniform object arrays (tabular), or mixed
        if len(obj) == 0:
            # empty array: represent as key[0]:
            header = f"{prefix}[0]" if key_name is not None else f"{indent}[0]"
            out_lines.append(header + ":")
            return "\n".join(out_lines)

        # check for primitive array
        if all(not isinstance(x, (dict, list)) for x in obj):
            # compact single-line CSV style
            vals = ",".join(_primitive_to_toon_value(x) for x in obj)
            header = f"{prefix}[{len(obj)}]" if key_name is not None else f"{indent}[{len(obj)}]"
            out_lines.append(f"{header}: {vals}")
            return "\n".join(out_lines)

        # check for uniform array of objects -> tabular
        uniform, fields = is_uniform_object_array(obj)
        if uniform:
            # header: key[N]{f1,f2,...}:
            fields_braced = "{" + ",".join(fields) + "}"
            header = f"{prefix}[{len(obj)}]{fields_braced}" if key_name is not None else f"{indent}[{len(obj)}]{fields_braced}"
            out_lines.append(f"{header}:")
            # each row as CSV line
            for row in obj:
                row_vals = []
                for f in fields:
                    row_vals.append(_primitive_to_toon_value(row.get(f)))
                out_lines.append(_indent(level + 1) + ",".join(row_vals))
            return "\n".join(out_lines)

        # fallback: non-uniform or nested -> list each element as indented item
        if key_name is not None:
            out_lines.append(f"{prefix}")
        for item in obj:
            # for each item, produce nested anonymous entry
            if isinstance(item, (dict, list)):
                out_lines.append(json_to_toon(item, key_name=None, level=level + (1 if key_name is not None else 0) + 1))
            else:
                out_lines.append(_indent(level + 1) + _primitive_to_toon_value(item))
        return "\n".join(out_lines)

    # primitive
    if key_name is not None:
        out_lines.append(f"{prefix} {_primitive_to_toon_value(obj)}")
    else:
        out_lines.append(_primitive_to_toon_value(obj))
    return "\n".join(out_lines)

####################################
# CSV -> TOON helper
####################################
def csv_to_toon(csv_text: str, root_name: str = "rows") -> str:
    df = pd.read_csv(StringIO(csv_text))
    # convert to list of dicts preserving column order
    records = df.where(pd.notnull(df), None).to_dict(orient="records")
    # Ensure keys ordering: pandas columns order
    ordered_records = []
    cols = list(df.columns)
    for r in records:
        ordered_records.append({c: r.get(c) for c in cols})
    top = {root_name: ordered_records}
    return json_to_toon(top, key_name=None)

####################################
# UI
####################################
uploaded = st.file_uploader("Upload CSV or JSON file", type=["csv", "json", "txt"], accept_multiple_files=False)
root_name = st.text_input("TOON root name (for CSV files or top-level array)", value="data")

if uploaded:
    content = uploaded.getvalue().decode("utf-8")
    st.subheader("File preview")
    st.code(content[:4000] + ("..." if len(content) > 4000 else ""), language="json")

    if uploaded.type == "text/csv" or uploaded.name.lower().endswith(".csv"):
        st.info("Detected CSV file. Converting CSV rows into a TOON table (uniform array).")
        try:
            toon_text = csv_to_toon(content, root_name=root_name or "rows")
        except Exception as e:
            st.error(f"CSV parsing failed: {e}")
            toon_text = ""
    else:
        # try parse JSON (could be top-level array or object)
        st.info("Detected JSON/text file. Parsing JSON and converting.")
        try:
            parsed = json.loads(content)
        except Exception as e:
            st.error(f"JSON parsing failed: {e}")
            parsed = None

        if parsed is not None:
            # if top-level is array, wrap in root_name
            if isinstance(parsed, list):
                top = {root_name or "items": parsed}
                toon_text = json_to_toon(top, key_name=None)
            else:
                toon_text = json_to_toon(parsed, key_name=None)

    if toon_text:
        st.subheader("TOON output (preview)")
        st.code(toon_text[:10000] + ("..." if len(toon_text) > 10000 else ""), language="yaml")

        # Download button
        default_filename = uploaded.name.rsplit(".", 1)[0] + ".toon"
        st.download_button(
            "Download TOON file",
            data=toon_text,
            file_name=default_filename,
            mime="text/plain"
        )

        st.markdown("**Notes:** This tool focuses on CSV/JSON → TOON. Validation and TOON→JSON round-trip are not performed here.")
else:
    st.info("Upload a CSV or JSON file to convert it to TOON. The converter tries to make arrays of uniform objects into compact tabular sections.")
