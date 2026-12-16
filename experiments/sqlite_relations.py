"""Examina relações aparentes num esquema SQLite em memória, sem bloquear a entrega."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3
import sys


LIMIT = 512 * 1024
_LEADING = re.compile(r"(?:\s+|--[^\n]*(?:\n|$)|/\*.*?\*/)*", re.S)
_TABLE = re.compile(
    r'CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?'
    r'(?:[a-z_]\w*|"[a-z_]\w*"|\[[a-z_]\w*\]|`[a-z_]\w*`)\s*\(', re.I | re.ASCII,
)


def _statements(sql):
    """Let SQLite handle semicolons inside quotes. Refuse mixed scripts."""
    if len(sql.encode("utf-8")) > LIMIT or sql.count(";") > 2048:
        raise ValueError("Esquema muito grande para o experimento.")
    start = 0
    for end, char in enumerate(sql, 1):
        if char == ";" and sqlite3.complete_statement(sql[start:end]):
            yield sql[start:end]
            start = end
    yield sql[start:]


def _load(db, sql):
    forbidden = {sqlite3.SQLITE_ATTACH, sqlite3.SQLITE_DETACH, sqlite3.SQLITE_PRAGMA,
                 sqlite3.SQLITE_SELECT, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_CREATE_VTABLE}
    db.execute("PRAGMA temp_store = MEMORY")
    db.set_authorizer(lambda op, *_: sqlite3.SQLITE_DENY if op in forbidden else sqlite3.SQLITE_OK)
    try:
        for raw in _statements(sql):
            statement = raw[_LEADING.match(raw).end():]
            if not statement:
                continue
            if not _TABLE.match(statement):
                raise ValueError("Forneça apenas CREATE TABLE com nomes simples e colunas explícitas.")
            db.execute(statement)
    finally:
        db.set_authorizer(None)


def _affinity(declared):
    kind = declared.upper()
    if "INT" in kind:
        return "INTEGER"
    if any(t in kind for t in ("TEXT", "CHAR", "CLOB")):
        return "TEXT"
    if "BLOB" in kind or not kind:
        return "BLOB"
    if any(t in kind for t in ("REAL", "FLOA", "DOUB")):
        return "REAL"
    return "NUMERIC"


def _foreign_keys(db, table, columns):
    """Preserve group identity. Two separate foreign keys are not a composite key."""
    groups = {}
    for key, seq, dest, source, target in db.execute(
            'SELECT id, seq, "table", "from", "to" FROM pragma_foreign_key_list(?)', (table,)):
        dest = dest.lower()
        if target is None:
            target = next((k for k, (_, pk) in columns.get(dest, {}).items() if pk == seq + 1), "")
        groups.setdefault((key, dest), {})[source.lower()] = target.lower()
    return groups


def _findings(db, table, columns):
    local = columns[table]
    keys = _foreign_keys(db, table, columns)
    for column, (kind, _) in local.items():
        links = {dest for (_, dest), pairs in keys.items() if column in pairs}
        if links:
            if "company_id" not in local or column == "company_id":
                continue
            for dest in sorted(links):
                if "company_id" not in columns.get(dest, {}):
                    continue
                if not any(d == dest and column in pairs and pairs.get("company_id") == "company_id"
                           for (_, d), pairs in keys.items()):
                    yield dict(kind="fk_sem_empresa", table=table, column=column, target=dest)
            continue
        if not column.endswith("_id"):
            continue
        stem = column[:-3]
        names = {stem, stem + "s"}
        if stem.endswith("y"):
            names.add(stem[:-1] + "ies")
        candidates = [dest for dest in names if dest in columns and "id" in columns[dest]
                      and columns[dest]["id"][0] == kind]
        if len(candidates) == 1:
            yield dict(kind="relacao_sem_fk", table=table, column=column, target=candidates[0])


def analyze_sql(sql: str) -> dict:
    with closing(sqlite3.connect(":memory:")) as db:
        _load(db, sql)
        columns = {}
        for (name,) in db.execute("SELECT name FROM sqlite_schema WHERE type='table' ORDER BY name"):
            if not name.lower().startswith("sqlite_"):
                rows = db.execute("SELECT name, type, pk FROM pragma_table_info(?)", (name,))
                columns[name.lower()] = {col.lower(): (_affinity(kind), pk) for col, kind, pk in rows}
        if not columns:
            raise ValueError("Nenhuma tabela para analisar.")
        findings = [row for table in columns for row in _findings(db, table, columns)]
    for row in findings:
        row["evidence"] = "indicio"
        row["suggestion"] = "Teste uma referência inexistente em banco descartável."
        if all("company_id" in columns[key] for key in (row["table"], row["target"])):
            row["suggestion"] += " Teste também uma referência de outra empresa."
    return {"tables": list(columns), "findings": findings,
            "scope": "Apenas estrutura declarada. O isolamento entre empresas requer teste independente."}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("schema", type=Path, help="arquivo .sql relativo ao diretório atual")
    path = parser.parse_args(argv).schema
    try:
        if (path.anchor or ".." in path.parts or path.suffix.lower() != ".sql"
                or path.resolve(strict=True) != Path.cwd().resolve() / path or not path.is_file()):
            raise ValueError("Use um arquivo .sql local dentro do diretório atual.")
        with path.open("rb") as src:
            raw = src.read(LIMIT + 1)
        if len(raw) > LIMIT:
            raise ValueError("O limite é 512 KiB.")
        result = analyze_sql(raw.decode("utf-8-sig"))
    except (OSError, ValueError, sqlite3.Error, RuntimeError) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
