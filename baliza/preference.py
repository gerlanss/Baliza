"""Escolha por raiz. O perfil pode recusar, mas só o projeto pode autorizar."""
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
import sys
import unicodedata

from .manifest import confined

FILE = ".baliza/preferences/integracao.txt"
IGNORE = ".baliza/preferences/.gitignore"
PRIVATE = b"/integracao.txt\n/.gitignore\n"
LIMIT = 4096
OFFER = ("Quer integrar a Baliza neste projeto? A IA poderá documentar e reorganizar "
         "código e rodar verificações locais.")
QUESTION = OFFER + " Vale responder com tuas palavras. A escolha vale só para este projeto."
OPTIONS = ["Sim", "Não", "Depois"]
AFFIRMATIVE = ("sim", "s", "yes", "pode integrar", "quero integrar", "sim, pode integrar")
REFUSALS = {"no", "later"}


def _profile_file(root):
    """Identifique a raiz sem guardar seu nome nem misturar projetos homônimos."""
    root = root.resolve()
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home()/"AppData"/"Local")
    else:
        base = Path(os.environ.get("XDG_STATE_HOME") or Path.home()/".local"/"state")
    if not base.is_absolute():
        return None
    base = base.resolve()
    key = sha256(os.path.normcase(str(root)).encode("utf-8")).hexdigest()
    name = f"Baliza/preferences/{key}.txt"
    if (base/name).is_relative_to(root):
        return None
    return confined(base, name)


@contextmanager
def _first_choice(path):
    """Uma oferta pode disputar a mesma raiz em dois clientes, com destinos diferentes."""
    if path is None:
        yield
        return
    lock = path.with_suffix(".lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    busy = "outra sessão já está registrando a escolha deste projeto"
    # Keep the lock tied to the process even when the client cancels a hook.
    if os.name == "nt":
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_TEMPORARY)
        except FileExistsError as exc:
            raise ValueError(busy) from exc
        try:
            yield
        finally:
            os.close(fd)
    else:
        import fcntl
        fd = os.open(lock, os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise ValueError(busy) from exc
            if not os.path.samestat(os.fstat(fd), lock.lstat()):
                raise ValueError(busy)
            try:
                yield
            finally:
                lock.unlink(missing_ok=True)
        finally:
            os.close(fd)


def native_policy():
    """Os adaptadores consultam a mesma preferência sem iniciar Python por ferramenta."""
    return dict(file=FILE, limit=LIMIT, yes=AFFIRMATIVE)


def integration_prompt(root, *, compact=False, reminder=False):
    """Return instructions for a first turn without exposing any saved reply."""
    try:
        status = state(root)["status"]
    except (OSError, ValueError, RuntimeError):
        return "" if reminder else "Preferência da Baliza ilegível. Confira baliza preference antes de integrar."
    if status != "ask":
        return ""
    if reminder:
        return ("Somente se o usuário respondeu à pergunta explícita de integração da Baliza, "
                "salve a resposta literal na raiz com baliza preference --answer TEXTO --apply. "
                "Nunca deduza consentimento de outra resposta.")
    if compact:
        return "Pergunte via baliza preference e use --answer TEXTO --apply."
    return (f'Primeiro pergunte “{OFFER}” Aceite Sim, Não, Depois ou texto livre. '
            "Aguarde a resposta e use na raiz baliza preference --answer TEXTO --apply com o texto literal.")


def _classify(answer):
    normalized = unicodedata.normalize("NFC", answer).casefold()
    key = " ".join(normalized.split()).rstrip(".!").strip()
    if key in AFFIRMATIVE:
        return "yes"
    # A cortesia só pode qualificar uma recusa. Não amplie o aceite automático.
    key = re.sub(r",? (?:obrigad[ao]|valeu|thanks|thank you)$", "", key)
    if key in {"n", "no", "sem baliza", "sem a baliza", "sem o baliza"} or re.fullmatch(
            r"(?:n[aã]o,? )?n[aã]o(?: quero)?(?: (?:integrar|usar|ativar|chamar))?(?: (?:[ao] )?baliza)?", key):
        return "no"
    if key in {"depois", "agora não", "agora nao", "mais tarde", "later"}:
        return "later"
    # Uma frase como "sim, mas só o mapa" contém uma condição. Nunca a reduza a sim.
    return "custom"


def _read(root, name):
    return _read_path(confined(root, name))


def _read_path(path):
    if path is None:
        return None
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or getattr(info, "st_reparse_tag", 0)
            or info.st_size > LIMIT):
        raise ValueError(f"preferência inválida em {path.name}")
    with path.open("rb") as handle:
        data = handle.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise ValueError(f"limite de {LIMIT} bytes em {path.name}")
    return data


def _answer(data):
    value = data.decode("utf-8-sig")
    if not value.strip() or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", value):
        raise ValueError(f"resposta vazia ou inválida em {FILE}")
    return value.strip()


def state(root, *, include_answer=False):
    profile = _profile_file(root)
    refusal = _read_path(profile)
    raw = refusal if refusal is not None else _read(root, FILE)
    if raw is None:
        return dict(status="ask", question=QUESTION, options=OPTIONS, allow_free_text=True,
                    save=["preference", "--answer", "<resposta literal>"], file=FILE)
    answer = _answer(raw)
    status = _classify(answer)
    if refusal is not None and status not in REFUSALS:
        raise ValueError("uma preferência no perfil só pode recusar ou adiar a integração")
    result = dict(status=status, file=str(profile) if refusal is not None else FILE)
    if include_answer:
        result["answer"] = answer
    if status == "yes":
        result["next"] = ["integrate", "--auto"]
    elif status == "custom":
        result["reason"] = "conditional_answer"
    return result


def update(root, *, answer=None, reset=False, first_only=False):
    if not root.is_dir():
        raise ValueError("raiz de projeto ausente")
    if answer is None and not reset:
        return state(root, include_answer=True)
    profile = _profile_file(root)
    with _first_choice(profile if first_only else None):
        original = _read(root, FILE)
        prior = _read_path(profile)
        if first_only and (original is not None or prior is not None):
            raise ValueError("já existe uma preferência neste projeto")
        target = confined(root, FILE)
        if reset:
            if original is not None:
                target.unlink()
            if prior is not None:
                profile.unlink()
        else:
            raw = (answer + "\n").encode("utf-8")
            if len(raw) > LIMIT:
                raise ValueError(f"resposta acima de {LIMIT} bytes")
            if _classify(_answer(raw)) in REFUSALS:
                if profile is None:
                    raise ValueError("não há uma pasta de preferências fora do projeto")
                if prior != raw:
                    from .install import atomic
                    atomic(profile, raw)
            else:
                _write_project(root, target, original, raw, first_only)
                # Uma nova escolha explícita só substitui a recusa após a gravação.
                if prior is not None and _read_path(profile) == prior:
                    profile.unlink()
        return state(root, include_answer=True)


def _write_project(root, target, original, raw, first_only):
    from .install import atomic
    ignore = _read(root, IGNORE)
    if ignore is None:
        atomic(confined(root, IGNORE), PRIVATE)
    elif ignore.replace(b"\r\n", b"\n") != PRIVATE:
        raise ValueError(f"preservado arquivo preexistente em {IGNORE}")
    if _read(root, FILE) != original:
        raise ValueError("a resposta mudou durante a gravação")
    if first_only:
        with target.open("xb") as handle:
            handle.write(raw)
    elif original != raw:
        atomic(target, raw)


def emit(result, *, text=False, blocked=False):
    stream = sys.stderr if blocked else sys.stdout
    if text:
        value = result.get("question", result["status"])
        if "answer" in result:
            value += " · " + result["answer"]
        print(value, file=stream)
    else:
        print(json.dumps(result, ensure_ascii=True, separators=(",", ":")), file=stream)
    return 2 if blocked else 0
