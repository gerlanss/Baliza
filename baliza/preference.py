"""Escolha de integração por projeto. Só uma resposta afirmativa inequívoca habilita a aplicação."""
import json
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
QUESTION = OFFER + " Vale responder com tuas palavras. Vou lembrar a resposta só aqui."
OPTIONS = ["Sim", "Não", "Depois"]
AFFIRMATIVE = ("sim", "s", "yes", "pode integrar", "quero integrar", "sim, pode integrar")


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
    if key in {"não", "nao", "n", "no", "não integrar", "nao integrar", "não quero", "nao quero"}:
        return "no"
    if key in {"depois", "agora não", "agora nao", "mais tarde", "later"}:
        return "later"
    # Uma frase como "sim, mas só o mapa" contém uma condição. Nunca a reduza a sim.
    return "custom"


def _read(root, name):
    path = confined(root, name)
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or getattr(info, "st_reparse_tag", 0)
            or info.st_size > LIMIT):
        raise ValueError(f"preferência local inválida em {name}")
    with path.open("rb") as handle:
        data = handle.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise ValueError(f"limite de {LIMIT} bytes em {name}")
    return data


def _answer(data):
    value = data.decode("utf-8-sig")
    if not value.strip() or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", value):
        raise ValueError(f"resposta vazia ou inválida em {FILE}")
    return value.strip()


def state(root, *, include_answer=False):
    raw = _read(root, FILE)
    if raw is None:
        return dict(status="ask", question=QUESTION, options=OPTIONS, allow_free_text=True,
                    save=["preference", "--answer", "<resposta literal>"], file=FILE)
    answer = _answer(raw)
    status = _classify(answer)
    result = dict(status=status, file=FILE)
    if include_answer:
        result["answer"] = answer
    if status == "yes":
        result["next"] = ["integrate", "--auto"]
    elif status == "custom":
        result["reason"] = "conditional_answer"
    return result


def update(root, *, answer=None, reset=False, first_only=False):
    from .install import atomic
    if not root.is_dir():
        raise ValueError("raiz de projeto ausente")
    if answer is not None or reset:
        original = _read(root, FILE)
        if first_only and original is not None:
            raise ValueError("já existe uma preferência neste projeto")
        target = confined(root, FILE)
        if reset:
            if original is not None:
                target.unlink()
        else:
            raw = (answer + "\n").encode("utf-8")
            if len(raw) > LIMIT:
                raise ValueError(f"resposta acima de {LIMIT} bytes")
            _answer(raw)
            ignore = _read(root, IGNORE)
            if ignore is None:
                atomic(confined(root, IGNORE), PRIVATE)
            elif ignore.replace(b"\r\n", b"\n") != PRIVATE:
                raise ValueError(f"preservado arquivo preexistente em {IGNORE}")
            if _read(root, FILE) != original:
                raise ValueError("a resposta mudou durante a gravação")
            if first_only:
                # A resposta de outra sessão ou uma edição manual têm precedência.
                with target.open("xb") as handle:
                    handle.write(raw)
            elif original != raw:
                atomic(target, raw)
    return state(root, include_answer=True)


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
