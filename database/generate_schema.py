"""Generate database/schema.sql (MySQL dialect) straight from the SQLAlchemy models.

    python database/generate_schema.py

Keeping the SQL generated from the models means the schema file can never drift from the code.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sqlalchemy.dialects import mysql                       # noqa: E402
from sqlalchemy.schema import CreateIndex, CreateTable      # noqa: E402

from backend.extensions import db                           # noqa: E402
import backend.models                                       # noqa: E402,F401

HEADER = """-- =====================================================================
-- SecureBank - MySQL 8.0+ schema (generated from backend/models by
-- database/generate_schema.py - do not edit by hand).
--
-- Usage:
--   mysql -u root -p < database/schema.sql
--
-- All data is SIMULATED. CHECK constraints require MySQL 8.0.16 or newer.
-- =====================================================================
CREATE DATABASE IF NOT EXISTS securebank_ai CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE securebank_ai;
SET FOREIGN_KEY_CHECKS = 0;

"""


def main():
    out = [HEADER]
    dialect = mysql.dialect()
    for table in db.metadata.sorted_tables:
        out.append(f"DROP TABLE IF EXISTS `{table.name}`;")
        ddl = str(CreateTable(table).compile(dialect=dialect)).rstrip()
        ddl += " ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;"
        out.append(ddl)
        for index in sorted(table.indexes, key=lambda i: i.name):
            out.append(str(CreateIndex(index).compile(dialect=dialect)).rstrip() + ";")
        out.append("")
    out.append("SET FOREIGN_KEY_CHECKS = 1;\n")
    (ROOT / "database" / "schema.sql").write_text("\n".join(out))
    print(f"Wrote database/schema.sql with {len(db.metadata.sorted_tables)} tables")


if __name__ == "__main__":
    main()
