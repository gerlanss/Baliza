"""Register a local Harness plugin without decoding or reserializing user YAML."""
from pathlib import Path
import re


PATCH = "cordis.patch.yml"
PROFILES = ("desktop", "headless", "web")
START = "# baliza-global begin "
END = "# baliza-global end"
PLUGIN_ID = "baliza-global"


def targets(home: Path, plugin: Path) -> list[Path]:
    """Shipped profiles can load a user patch even on their first launch."""
    profiles = home / "profiles"
    if not profiles.is_absolute() or profiles.resolve() != profiles:
        raise ValueError("diretório de perfis do Harness redirecionado")
    names = set(PROFILES)
    if profiles.exists():
        for folder in profiles.iterdir():
            if folder.is_symlink() or folder.resolve() != folder or not folder.is_dir():
                continue
            if (folder / PATCH).is_file() or (
                    (folder / "package.json").is_file() and (folder / "cordis.yml").is_file()):
                names.add(folder.name)
    return [profiles / name / PATCH for name in sorted(names)]


def _layout(text):
    """Accept a top-level patch sequence, or the shipped empty array."""
    top = [line for line in text.split("\n")
           if line.strip() and not line.lstrip().startswith("#")]
    if not top:
        return "list"
    if len(top) == 1 and re.fullmatch(r"\[\][ \t]*(?:#.*)?\r?", top[0]):
        return "array"
    if not top[0].startswith("- ") or any(
            not line.startswith(("- ", " ")) for line in top):
        raise ValueError("formato de perfil do Harness não reconhecido")
    return "list"


def _block(mode, uri, nl):
    # Absolute file URIs work from any profile, including Windows paths with spaces.
    return nl.join((START + mode, "- insert:", "    - id: " + PLUGIN_ID,
                    "      name: '" + uri + "'", "      config:",
                    "        enabled: true", END))


def _validate(text, uri):
    if PLUGIN_ID in text or uri in text:
        raise ValueError("entrada da Baliza duplicada ou alterada no Harness")
    return _layout(text)


def patch(path: Path, before: bytes | None, plugin: Path, *, remove=False) -> bytes | None:
    """Keep other patches, comments, line endings and any BOM byte-for-byte."""
    if path.name != PATCH:
        raise ValueError("caminho de perfil do Harness inválido")
    uri = plugin.as_uri()
    text = (before or b"").decode("utf8")
    bom = "\ufeff" if text.startswith("\ufeff") else ""
    text = text[len(bom):]
    if "\x00" in text or re.search(r"\r(?!\n)", text):
        raise ValueError("codificação inválida no perfil do Harness")
    marker = re.search(r"(?m)^# baliza-global begin (new|list|array)(\r?\n)", text)
    if marker:
        mode, nl = marker.groups()
        block = _block(mode, uri, nl)
        prefix = text[:marker.start()]
        tail = text[marker.start():]
        if not tail.startswith(block):
            raise ValueError("entrada da Baliza modificada no Harness")
        suffix = tail[len(block):]
        if mode != "array":
            if not suffix.startswith(nl):
                raise ValueError("fim do bloco da Baliza modificado no Harness")
            suffix = suffix[len(nl):]
        elif not re.match(r"[ \t]*(?:#[^\n]*)?(?:\r?\n|$)", suffix):
            raise ValueError("fim do bloco da Baliza modificado no Harness")
        rest = prefix + suffix
        if _validate(rest, uri) == "array":
            raise ValueError("listas de configuração do Harness conflitantes")
        if not remove:
            return before
        if mode == "new" and not rest and not bom:
            return None
        # A new patch may have been added after the original empty array.
        if mode == "array" and not re.search(r"(?m)^- ", rest):
            rest = prefix + "[]" + suffix
        return (bom + rest).encode("utf8")

    mode = _validate(text, uri) if before is not None else "new"
    if remove:
        return before
    nl = "\r\n" if "\r\n" in text else "\n"
    block = _block(mode, uri, nl)
    if mode == "array":
        text = re.sub(r"(?m)^\[\]", lambda _: block, text, count=1)
    else:
        text = block + nl + text
    return (bom + text).encode("utf8")
