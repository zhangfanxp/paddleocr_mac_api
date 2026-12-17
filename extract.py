"""Conservative helpers. No numeric inference, default units or merged-cell guessing."""
from decimal import Decimal
import re

CELL = re.compile(r"<\|?(fcel|ecel|lcel|ucel|xcel|nl|ched|rhed|srow)\|?>", re.I)

def table(text):
    source = text.strip()
    tokens = list(CELL.finditer(source))
    if not tokens or source[:tokens[0].start()].strip():
        return None, ["table_unparsed"]
    rows, row, warnings = [], [], []
    for i, match in enumerate(tokens):
        tag = match.group(1).lower()
        value = source[match.end():tokens[i+1].start() if i+1 < len(tokens) else None].strip()
        if tag == "nl":
            if value or not row:
                return None, ["table_unparsed"]
            rows.append(row)
            row = []
        elif tag in {"lcel", "ucel", "xcel"}:
            if value:
                return None, ["table_unparsed"]
            if "merged_cells" not in warnings:
                warnings.append("merged_cells")
            row.append(None)
        elif tag == "ecel":
            if value:
                return None, ["table_unparsed"]
            row.append("")
        else:
            row.append(value)
    if row:
        rows.append(row)
        warnings.append("missing_final_row_marker")
    if not rows or not any(any(c for c in r) for r in rows):
        return None, ["table_unparsed"]
    if len({len(r) for r in rows}) > 1:
        warnings.append("uneven_columns")
    return rows, warnings

# Only explicit label + ASCII number + unit. No numbers are filled from arithmetic.
LABELS = {"毛重": "gross", "皮重": "tare", "净重": "net"}
LABEL = re.compile(r"(毛|皮|净)[ \t]*重")
VALUE = re.compile(
    r"[ \t:：=]*([0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.([0-9]+))?[ \t]*"
    r"(千克|公斤|kg|吨|t)(?=$|[\s,，。;；|/]|[毛皮净]重)", re.I)

def ticket(text):
    weights = {key: None for key in LABELS.values()}
    hits = list(LABEL.finditer(text))
    for key, name in LABELS.items():
        pos = [m.end() for m in hits if m.group(1) == key[0]]
        if len(pos) != 1:
            continue
        m = VALUE.match(text, pos[0])
        if not m:
            continue
        num = m[1].replace(",", "") + (("." + m[2]) if m[2] is not None else "")
        if len(num) > 20:
            continue
        unit = "t" if m[3].lower() in ("吨", "t") else "kg"
        weights[name] = {"value": num, "unit": unit}
    check = None
    if all(weights.values()):
        kg = {k: Decimal(v["value"]) * (1000 if v["unit"] == "t" else 1)
              for k, v in weights.items()}
        check = kg["gross"] - kg["tare"] == kg["net"]
    return weights, check

def structured(task, text, truncated):
    data, flags = {}, []
    if not text.strip():
        flags.append("empty_output")
    if truncated:
        flags.append("possible_truncation")
    if task == "table":
        data["rows"], more = table(text)
        flags.extend(more)
    if task == "ticket":
        data["weights"], check = ticket(text)
        data["weight_check_passed"] = None if truncated else check
        if check is None:
            flags.append("weights_incomplete")
        elif not check:
            flags.append("weight_mismatch")
    return data, flags
