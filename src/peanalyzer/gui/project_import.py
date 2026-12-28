"""Read a lab worksheet into independent pool drafts using the official sample parser."""

import io
from collections import defaultdict
from hashlib import sha256

from openpyxl import Workbook, load_workbook

from peanalyzer.gui.sample_workbook import (
    COLUMNS,
    MAX_ROWS,
    REQUIRED,
    inspect_zip,
    parse,
    value,
)


def shared_barcodes(rows, selected, profile):
    """Report shared IDs or complete sequence pairs without comparing amplicons."""
    by_key = defaultdict(list)
    for number, pool, label, row in rows:
        barcode = row["barcode_id"]
        entry = (number, label, barcode)
        # Compare catalog IDs conservatively for warnings only. Keep the original for strict validation.
        risk_id = barcode.upper() if profile == "qi_hitom_v1" else barcode
        by_key[pool, ("id", risk_id)].append(entry)
        # The bundled catalog uniquely binds each shorthand ID to its sequence pair.
        pair = (row.get("forward_barcode", ""), row.get("reverse_barcode", ""))
        if profile == "custom" and not all(pair):
            raise ValueError(f"Row {number}: provide both custom barcode sequences for the sharing check.")
        if all(pair):
            by_key[pool, ("pair", *(s.upper() for s in pair))].append(entry)

    warnings = {}
    for (pool, _), entries in by_key.items():
        labels = list(dict.fromkeys(label for _, label, _ in entries))
        if len(labels) > 1 and selected in labels:
            numbers = tuple(number for number, _, _ in entries)
            warnings[numbers] = dict(
                pool=pool,
                targets=labels,
                rows=list(numbers),
                barcodes=list(dict.fromkeys(code for _, _, code in entries)),
            )
    return list(warnings.values())


def inspect_sheet(data, sheet_name, mapping=None, profile="qi_hitom_v1", header_row=1, target=""):
    if not 1 <= header_row <= 50:
        raise ValueError("Select a header row from 1 to 50.")
    inspect_zip(data, project=True)
    book = load_workbook(io.BytesIO(data), data_only=False, keep_links=False)
    errors = []
    try:
        if book.defined_names or any(s.sheet_state != "visible" for s in book):
            raise ValueError("Hidden sheets and named ranges are unsupported.")
        sheet = book[sheet_name] if sheet_name in book else book.active
        if sheet_name and sheet_name != sheet.title:
            raise ValueError("Select a worksheet in this file.")
        if (
            sheet.max_row > MAX_ROWS + header_row
            or sheet.max_column > 100
            or sheet.merged_cells
            or sheet.tables
            or any(d.hidden for d in (*sheet.row_dimensions.values(), *sheet.column_dimensions.values()))
        ):
            raise ValueError("Use at most 1000 rows, 100 columns and plain visible cells.")
        headers = [value(c, header_row, "header", errors) for c in sheet[header_row]]
        if errors or not all(headers) or len(set(headers)) != len(headers):
            raise ValueError("Headers must be plain, unique and nonempty.")
        result = dict(
            sheet=sheet.title,
            sheets=book.sheetnames,
            headers=headers,
            fields=["pool_id", *COLUMNS, "target"],
            unmapped=[h for h in headers if h not in (mapping or {}).values()],
            targets=[],
            excluded=[],
            shared_barcodes=[],
            required=["pool_id", *sorted(REQUIRED)],
            sha256=sha256(data).hexdigest(),
            pools=[],
            errors=errors,
        )
        if target and "target" not in (mapping or {}):
            raise ValueError("Map a target column before selecting a target.")
        if not mapping:
            return result
        if (
            set(mapping) - set(result["fields"])
            or set(result["required"]) - set(mapping)
            or set(mapping.values()) - set(headers)
            or len(set(mapping.values())) != len(mapping)
        ):
            raise ValueError("Map each required field to a separate worksheet column.")
        records = []
        for number, cells in enumerate(sheet.iter_rows(min_row=header_row + 1), header_row + 1):
            row = {}
            for field, title in mapping.items():
                cell = cells[headers.index(title)]
                if field == "target":
                    if (
                        cell.data_type in ("f", "e")
                        or not isinstance(cell.value, str)
                        or not cell.value.strip()
                        or cell.value != cell.value.strip()
                    ):
                        raise ValueError(
                            f"Row {number}: use nonempty text without surrounding spaces for target."
                        )
                if field in ("pool_id", "barcode_id", "sample_name") and not isinstance(cell.value, str):
                    raise ValueError(f"Row {number}: use text for {field} to preserve IDs.")
                row[field] = value(cell, number, field, errors)
            pool = row.pop("pool_id")
            if not pool:
                raise ValueError(f"Row {number}: missing pool ID.")
            label = row.pop("target", "")
            records.append((number, pool, label, row))
        if "target" in mapping:
            labels = result["targets"] = list(dict.fromkeys(r[2] for r in records))
            if target and target not in labels:
                raise ValueError("Select an exact worksheet target.")
            if not target and len(labels) > 1:
                return result
            if labels:
                target = target or labels[0]
            if len(labels) > 1:
                result["shared_barcodes"] = shared_barcodes(records, target, profile)
        groups = defaultdict(list)
        for number, pool, label, row in records:
            if label != target:
                result["excluded"].append(dict(pool=pool, target=label, row=number))
                continue
            groups[pool].append((number, row))
        if not groups or len(groups) > 100:
            raise ValueError("Select a sheet with 1–100 pools.")
        for pool, rows in groups.items():
            normalized = Workbook()
            normalized.active.title = "Samples"
            normalized.active.append(COLUMNS)
            for _, row in rows:
                normalized.active.append([row.get(k) for k in COLUMNS])
            stream = io.BytesIO()
            normalized.save(stream)
            checked = parse(stream.getvalue(), profile)
            for issue in checked["errors"]:
                if 2 <= issue["row"] <= len(rows) + 1:
                    issue["row"] = rows[issue["row"] - 2][0]
                errors.append(issue)
            result["pools"].append(dict(id=pool, rows=[n for n, _ in rows], samples=checked["samples"]))
        if errors:
            result["pools"] = []
        return result
    finally:
        book.close()
