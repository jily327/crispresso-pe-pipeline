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


def inspect_sheet(data, sheet_name, mapping=None, profile="qi_hitom_v1", header_row=1):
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
            fields=["pool_id", *COLUMNS],
            required=["pool_id", *sorted(REQUIRED)],
            sha256=sha256(data).hexdigest(),
            pools=[],
            errors=errors,
        )
        if not mapping:
            return result
        if (
            set(mapping) - set(result["fields"])
            or set(result["required"]) - set(mapping)
            or set(mapping.values()) - set(headers)
            or len(set(mapping.values())) != len(mapping)
        ):
            raise ValueError("Map each required field to a separate worksheet column.")
        groups = defaultdict(list)
        for number, cells in enumerate(sheet.iter_rows(min_row=header_row + 1), header_row + 1):
            row = {}
            for field, title in mapping.items():
                cell = cells[headers.index(title)]
                if field in ("pool_id", "barcode_id", "sample_name") and not isinstance(cell.value, str):
                    raise ValueError(f"Row {number}: use text for {field} to preserve IDs.")
                row[field] = value(cell, number, field, errors)
            pool = row.pop("pool_id")
            if not pool:
                raise ValueError(f"Row {number}: missing pool ID.")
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
