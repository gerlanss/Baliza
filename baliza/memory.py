"""Optional memory of text queries. Only hashes and expiration are persisted."""
import json
import os
import sqlite3
from time import time

from .index import _open, token

TTL = 12 * 3600
MAX_QUERIES = 64


def _sections(text):
    blocks = []
    for line in text.splitlines():
        if not line:
            continue
        if blocks and (line.startswith("  ") or blocks[-1][0] == "# arquitetura:mapa-inicio"
                       and blocks[-1][-1] != "# arquitetura:mapa-fim"):
            blocks[-1].append(line)
        else:
            blocks.append([line])
    return ["\n".join(block) for block in blocks]


def delta(man, args, text):
    session = args.session or os.getenv("BALIZA_SESSION")
    if not session and (man.workspace / ".baliza/install.json").is_file():
        session = os.getenv("CODEX_THREAD_ID")
    if not session:
        return text
    db = _open(man)
    if db is None:
        return text
    try:
        now = int(time())
        identity = token(json.dumps([session, man.sha256, args.cmd, args.file, args.symbol,
                                     args.line, getattr(args, "limit", None)]))
        blocks = _sections(text)
        hashes = [token(part) for part in blocks]
        with db:
            db.execute("""CREATE TABLE IF NOT EXISTS seen_context(
                query TEXT PRIMARY KEY, expires INTEGER NOT NULL, hashes TEXT NOT NULL)""")
            db.execute("DELETE FROM seen_context WHERE expires<=?", (now,))
            row = db.execute("SELECT hashes FROM seen_context WHERE query=?", (identity,)).fetchone()
            previous = json.loads(row[0]) if row else []
            if not isinstance(previous, list) or not all(isinstance(h,str) for h in previous):
                previous = []
            if previous == hashes:
                return ""
            db.execute("INSERT OR REPLACE INTO seen_context VALUES (?,?,?)",
                       (identity, now+TTL, json.dumps(hashes)))
            db.execute("""DELETE FROM seen_context WHERE rowid IN
                (SELECT rowid FROM seen_context ORDER BY rowid DESC LIMIT -1 OFFSET ?)""", (MAX_QUERIES,))
        if not previous:
            return text
        new = [block for block, digest in zip(blocks, hashes) if digest not in previous]
        if set(previous) - set(hashes):
            new.append("Previous context changed. Use --full to review the complete set.")
        return "\n".join(new)
    except (sqlite3.Error, ValueError, TypeError, RecursionError):
        return text
    finally:
        db.close()
