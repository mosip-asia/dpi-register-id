"""Build SQL to load MOSIP's identity schema into mosip_master.identity_schema."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import openpyxl


def main() -> None:
    xlsx_path = Path(sys.argv[1])
    schema_py = Path(sys.argv[2])
    required_json = Path(sys.argv[3])
    out_sql = Path(sys.argv[4])

    wb = openpyxl.load_workbook(xlsx_path)
    rows = list(wb.active.iter_rows(values_only=True))
    row = dict(zip(rows[0], rows[1]))
    schema = json.loads(row["schema_json"])

    required = json.loads(required_json.read_text(encoding="utf-8"))
    schema["properties"]["identity"]["required"] = required

    version_line = next(
        line
        for line in schema_py.read_text(encoding="utf-8").splitlines()
        if line.startswith("SCHEMA_VERSION")
    )
    schema_version = float(version_line.split("=")[1].strip())
    row["id_version"] = schema_version

    def q(value: object) -> str:
        if value is None:
            return "NULL"
        return "'" + str(value).replace("'", "''") + "'"

    sql = (
        "DELETE FROM master.identity_schema;\n"
        "INSERT INTO master.identity_schema (id, id_version, title, description, schema_json, status_code, add_props,"
        " effective_from, lang_code, is_active, cr_by, cr_dtimes) VALUES ("
        f"{q(row['id'])}, {row['id_version']}, {q(row['title'])}, {q(row['description'])}, "
        f"{q(json.dumps(schema))}, {q(row['status_code'])}, {str(bool(row['add_props'])).lower()}, now(), "
        f"{q(row['lang_code'] or 'eng')}, true, 'compose-db-init', now());\n"
    )
    out_sql.write_text(sql, encoding="utf-8")
    print(f"schema SQL ready: id_version={schema_version}, required={len(required)} fields")


if __name__ == "__main__":
    main()
