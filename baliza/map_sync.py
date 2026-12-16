"""Atualize somente um mapa já integrado, sem perder a reversão do lote anterior."""
from pathlib import PurePosixPath

from . import integration as tx, limits, preference
from .install import encoded
from .project_map import MAP, checked_map, generate


def _validated_record(root, raw, current):
    record = tx._receipt(raw)
    before, after = record["before"], record["after"]
    selections, moves = record["annotate"], record["extract"]
    if (record.keys() - {"format", "before", "after", "annotate", "extract", "documentation", "tests"}
            or record.get("documentation", "0.9.0") != "0.9.0" or len(moves) > 100):
        raise ValueError("registro de integração incompatível")
    names = set(selections)
    for origin, _, target in moves:
        names.update((origin, target))
    if (len(names) > 100 or MAP in names or set(before) != {*names, MAP}
            or before.keys() != after.keys() or after[MAP] != tx._stamp(current)):
        raise ValueError("mapa ou recibo divergente")
    checked_map(current)
    checked_map(tx._decode(before[MAP]))

    # As fontes podem ter mudado ou saído de lugar. Valide os hashes históricos
    # contra o próprio lote, sem tomar as edições posteriores como parte dele.
    originals = {}
    for path in names:
        tx._file(root, path)
        if any(p.startswith(".") for p in PurePosixPath(path).parts):
            raise ValueError("caminho interno no recibo")
        data = tx._decode(before[path])
        if data is not None and len(data) > tx.MAX_FILE:
            raise ValueError("cópia de origem acima do limite")
        originals[path] = data
    replay = tx._transform(originals, selections, moves,
                           responsibility=record.get("documentation") == "0.9.0")
    if any(after[p] != tx._stamp(replay[p]) for p in names):
        raise ValueError("não foi possível reproduzir o lote")
    return record


def sync(project, *, apply: bool):
    """Sem alterações em fontes, execução de comandos ou aquisição de mapa alheio."""
    root = project.root
    try:
        if preference.state(root)["status"] != "yes":
            return {"status": "disabled"}
        if tx._file(root, ".baliza/integrate.lock").exists():
            return {"status": "busy"}
        raw = tx._read(root, tx.RECEIPT)
        if raw is None:
            return {"status": "unmanaged"}
        current = tx._read(root, MAP)
        if current is None:
            return {"status": "unmanaged"}
        if tx._read(root, tx.IGNORE) != tx.PRIVATE:
            return {"status": "conflict"}
        if project.skipped:
            return {"status": "partial"}
        record = _validated_record(root, raw, current)
        # O manifesto, quando presente, pode influenciar o mapa sem integrar o
        # índice de fontes. A transação revalida também essa entrada de leitura.
        manifest = tx._read(root, "architecture.json")
        updated = generate(project, project.overview(), limits.audit(project))
        if b"\r\n" in current:
            updated = updated.replace(b"\n", b"\r\n")
        if updated == current:
            return {"status": "current"}
        if not apply:
            return {"status": "stale"}
        checked_map(updated)
        record["after"][MAP] = tx._stamp(updated)
        new_raw = encoded(record)
        if len(new_raw) > tx.MAX_RECORD or len(updated) > tx.MAX_FILE:
            return {"status": "partial"}
        old = {MAP: current, tx.RECEIPT: raw, tx.IGNORE: tx.PRIVATE, "architecture.json": manifest}
        new = {**old, MAP: updated, tx.RECEIPT: new_raw}
        # Mesma trava, releitura de fontes e preferência, escrita atômica por
        # arquivo e restauração do recibo em caso de falha na gravação do mapa.
        tx._apply(project, old, new, [], undo=False)
        return {"status": "updated"}
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        # Falha local de manutenção nunca transforma um check válido em bloqueio.
        return {"status": "conflict"}
