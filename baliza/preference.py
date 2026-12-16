"""Choice per root. The profile can decline, but only the project can authorize."""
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
OFFER_EN = ("Would you like to integrate Baliza into this project? The AI may document and reorganize "
            "code and run local checks.")
QUESTION = OFFER_EN + " You may answer in your own words. This choice applies only to this project."
OPTIONS = ["Yes", "No", "Later"]
AFFIRMATIVE = ("sim", "s", "yes", "yes please", "yes, please", "yes, integrate",
               "yes, integrate baliza", "yes, go ahead", "yes go ahead",
               "pode integrar", "quero integrar", "sim, pode integrar",
               "sim, pode fazer isso", "sim pode fazer isso", "claro que sim",
               "sí", "sí, intégralo", "si, integralo")
REFUSALS = {"no", "later"}


def _profile_file(root):
    """Identify the root without storing its name or mixing projects with the same name."""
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
    """Two clients can race to record an offer for one root at different destinations."""
    if path is None:
        yield
        return
    lock = path.with_suffix(".lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    busy = "another session is already recording this project's choice"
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
    """Adapters query the same preference without starting Python for every tool call."""
    return dict(file=FILE, limit=LIMIT, yes=AFFIRMATIVE)


def integration_prompt(root, *, compact=False, reminder=False):
    """Return instructions for a first turn without exposing any saved reply."""
    try:
        status = state(root)["status"]
    except (OSError, ValueError, RuntimeError):
        return "" if reminder else "Baliza preference is unreadable. Check baliza preference before integrating."
    if status != "ask":
        return ""
    if reminder:
        return ("Only for an unambiguous, unconditional reply to the integration offer, "
                "internally record Yes, No or Later with baliza preference --answer TEXT --apply. "
                "Never infer consent or ask the user to run commands.")
    if compact:
        return "Ask via baliza preference; save only clear Yes/No/Later."
    return (f'Ask in the user\'s language: "{OFFER_EN}" Accept free text. '
            "Only if clear and unconditional, record Yes, No or Later with "
            "baliza preference --answer TEXT --apply. If unclear, do not integrate.")


def _classify(answer):
    normalized = unicodedata.normalize("NFC", answer).casefold()
    key = " ".join(normalized.split()).rstrip(".!").strip()
    if key in AFFIRMATIVE:
        return "yes"
    # Courtesy can qualify a refusal only. Do not broaden automatic acceptance.
    key = re.sub(r",? (?:obrigad[ao]|valeu|thanks|thank you)$", "", key)
    if key in {"n", "no", "sem baliza", "sem a baliza", "sem o baliza"} or re.fullmatch(
            r"(?:n[aã]o,? )?n[aã]o(?: quero)?(?: (?:integrar|usar|ativar|chamar))?(?: (?:[ao] )?baliza)?", key):
        return "no"
    if key in {"depois", "agora não", "agora nao", "mais tarde", "later", "not now", "maybe later"}:
        return "later"
    # A response such as "yes, but only the map" is conditional. Never reduce it to yes.
    return "custom"


def documentation_language(answer):
    """Use Portuguese for recognized Portuguese approvals, English as fallback."""
    key = " ".join(unicodedata.normalize("NFC", answer).casefold().split()).rstrip(".!")
    portuguese = {"sim", "s", "pode integrar", "quero integrar", "sim, pode integrar",
                  "sim, pode fazer isso", "sim pode fazer isso", "claro que sim"}
    return "pt" if key in portuguese else "en"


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
        raise ValueError(f"invalid preference in {path.name}")
    with path.open("rb") as handle:
        data = handle.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise ValueError(f"{LIMIT}-byte limit in {path.name}")
    return data


def _answer(data):
    value = data.decode("utf-8-sig")
    if not value.strip() or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", value):
        raise ValueError(f"empty or invalid answer in {FILE}")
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
        raise ValueError("a profile preference can only decline or defer integration")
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
        raise ValueError("project root is missing")
    if answer is None and not reset:
        return state(root, include_answer=True)
    profile = _profile_file(root)
    with _first_choice(profile if first_only else None):
        original = _read(root, FILE)
        prior = _read_path(profile)
        if first_only and (original is not None or prior is not None):
            raise ValueError("a preference already exists in this project")
        target = confined(root, FILE)
        if reset:
            if original is not None:
                target.unlink()
            if prior is not None:
                profile.unlink()
        else:
            raw = (answer + "\n").encode("utf-8")
            if len(raw) > LIMIT:
                raise ValueError(f"answer exceeds {LIMIT} bytes")
            if _classify(_answer(raw)) in REFUSALS:
                if profile is None:
                    raise ValueError("no preferences folder is available outside the project")
                if prior != raw:
                    from .install import atomic
                    atomic(profile, raw)
            else:
                _write_project(root, target, original, raw, first_only)
                # A new explicit choice replaces a refusal only after it is saved.
                if prior is not None and _read_path(profile) == prior:
                    profile.unlink()
        return state(root, include_answer=True)


def _write_project(root, target, original, raw, first_only):
    from .install import atomic
    ignore = _read(root, IGNORE)
    if ignore is None:
        atomic(confined(root, IGNORE), PRIVATE)
    elif ignore.replace(b"\r\n", b"\n") != PRIVATE:
        raise ValueError(f"preserved pre-existing file at {IGNORE}")
    if _read(root, FILE) != original:
        raise ValueError("the answer changed while saving")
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
