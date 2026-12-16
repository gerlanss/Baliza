"""Local, bilingual SAPI narration. The captions remain unchanged."""

from pathlib import Path
import re
import wave


_VOICES = {"pt": "Microsoft Maria Desktop", "en": "Microsoft Zira Desktop"}
_DIGITS = {
    "pt": "zero um dois três quatro cinco seis sete oito nove".split(),
    "en": "zero one two three four five six seven eight nine".split(),
}
_TERMS = {
    "pt": {
        "GPT": "gê pê tê", "SQLite": "ésse quê éle láite", "SQL": "ésse quê éle",
        "AI": "êi ái", "OpenAI": "ôupen êi ái", "API": "á pê í", "APIs": "á pê ís",
        "CSV": "cê ésse vê", "SaaS": "software como serviço", "HTTP": "agá tê tê pê",
        "HTTPS": "agá tê tê pê ésse", "HTML": "agá tê eme éle", "CSS": "cê ésse ésse",
        "UI": "interface", "Pawline": "pó láin", "Python": "páiton", "cache": "quéche",
        "token": "tôuquen", "tokens": "tôuquens", "app": "aplicativo", "apps": "aplicativos",
        "dashboard": "painel", "dashboards": "painéis", "feedback": "retorno",
        "handoff": "passagem de trabalho", "desktop": "désqui tópi", "web": "uéb",
        "log": "registro", "logs": "registros", "browser": "navegador",
        "extra high": "extra alto", "bytes": "báites",
    },
    "en": {
        "GPT": "G P T", "SQLite": "S Q L light", "SQL": "S Q L", "OpenAI": "Open A I",
        "API": "A P I", "APIs": "A P I's", "CSV": "C S V", "SaaS": "software as a service",
        "HTTP": "H T T P", "HTTPS": "H T T P S", "HTML": "H T M L", "CSS": "C S S",
        "UI": "U I", "Pawline": "Paw Line", "Baliza": "Bah lee zah",
    },
}
_NUMBER = re.compile(
    r"(?<!\w)(?P<money>(?:US\s*)?\$\s*)?(?P<number>\d+(?:[.,]\d+)*)"
    r"(?P<unit>\s*(?:%|×|x\b|ms\b))?(?!\w)"
)


def _number(match, language):
    """Pronounce decimal places separately to preserve precise costs and timings."""
    pt = language == "pt"
    digits = _DIGITS[language]
    value = match["number"]
    unit = (match["unit"] or "").strip()
    money = bool(match["money"])
    if "." in value and "," in value:
        value = value.replace("." if value.rfind(".") < value.rfind(",") else ",", "")
    elif re.fullmatch(r"[1-9]\d{0,2}([.,]\d{3})+", value):
        if (len(value) > 7 or not (unit == "ms" or money)
                and (("." if pt else ",") in value or match.string[match.end():].startswith(" tokens"))):
            value = value.replace(".", "").replace(",", "")
    parts = re.split(r"[.,]", value)
    whole = parts[0].lstrip("0") or "0"
    spoken = digits[int(whole)] if len(whole) == 1 else whole
    if money and len(parts) == 2 and not parts[1][2:].strip("0"):
        cents = int(parts[1][:2].ljust(2, "0"))
        noun = ("dólar" if whole == "1" else "dólares") if pt else ("dollar" if whole == "1" else "dollars")
        amount = spoken + " " + noun
        if not cents:
            return amount
        unit = "centavo" if pt else "cent"
        small = (digits[cents] if cents < 10 else str(cents)) + " " + unit + ("s" if cents != 1 else "")
        return small if whole == "0" else amount + (" e " if pt else " and ") + small
    if len(parts) > 1:
        separator = " vírgula " if pt else " point "
        for fraction in parts[1:]:
            spoken += separator + " ".join(digits[int(n)] for n in fraction)
    singular = whole == "1" and not any(n != "0" for part in parts[1:] for n in part)
    if money:
        noun = ("dólar" if singular else "dólares") if pt else ("dollar" if singular else "dollars")
        spoken += " " + noun
    if unit == "%":
        spoken += " por cento" if pt else " percent"
    elif unit == "ms":
        spoken += " milissegundo" if pt else " millisecond"
        if not singular:
            spoken += "s"
    elif unit:
        spoken += " vezes" if pt else " times"
    return spoken


def _spoken(text, language):
    pt = language == "pt"
    text = re.sub(r"\bGPT[\s‐‑–-]*6[.,]1\b",
                  "gê pê tê seis ponto um" if pt else "G P T six point one", text, flags=re.I)
    text = re.sub(r"\bv?(\d{1,2})\.(\d{1,2})\.(\d+)\b",
                  r"\1 ponto \2 ponto \3" if pt else r"\1 point \2 point \3", text)
    if pt:
        text = re.sub(r"(?<![\w.,])([12])(?= (?:etapas?|fases?|linhas?|imagem|imagens|pastas?|"
                      r"chamadas?|respostas?|tentativas?|versões|versão|funções|função|clínicas?)\b)",
                      lambda m: "uma" if m[0] == "1" else "duas", text)
    text = re.sub(r"(?<=\d)\s*/\s*(?=\d)", " de " if pt else " out of ", text)
    text = _NUMBER.sub(lambda m: _number(m, language), text)
    terms = {k.lower(): v for k, v in _TERMS[language].items()}
    text = re.sub(r"\b(?:" + "|".join(map(re.escape, terms)) + r")\b",
                  lambda m: terms[m[0].lower()], text, flags=re.I)
    if pt:
        text = re.sub(r"\bIA\b", "i á", text)
    return " ".join(text.replace(" · ", ", ").replace(" — ", ", ").split())


def narrate(text, target, language):
    """Write a mono 22,050 Hz WAV and return its signed little-endian PCM16 samples."""
    if language not in _VOICES:
        raise ValueError("Expected 'pt' or 'en'.")
    spoken = _spoken(text, language)
    if not spoken:
        raise ValueError("Empty narration.")
    target = Path(target).absolute()
    if target.suffix.lower() != ".wav" or target.drive.startswith("\\\\"):
        raise ValueError("Expected a local WAV path.")

    import pythoncom
    from win32com.client import Dispatch

    pythoncom.CoInitialize()
    try:
        voice = Dispatch("SAPI.SpVoice")
        name = _VOICES[language]
        token = next((v for v in voice.GetVoices() if v.GetDescription().split(" - ")[0] == name), None)
        if token is None:
            raise RuntimeError(f"Missing local voice {name}")
        voice.Voice = token
        # Maria pauses longer at punctuation than Zira. Match their overall speaking pace.
        voice.Rate = 2 if language == "pt" else 0
        stream = Dispatch("SAPI.SpFileStream")
        stream.Format.Type = 22  # SAFT22kHz16BitMono
        stream.Open(str(target), 3, False)
        try:
            voice.AudioOutputStream = stream
            voice.Speak(spoken, 16)  # Synchronous plain text, no SAPI XML.
        finally:
            stream.Close()
    finally:
        pythoncom.CoUninitialize()
    with wave.open(str(target), "rb") as source:
        if (source.getnchannels(), source.getsampwidth(), source.getframerate()) != (1, 2, 22050):
            raise ValueError("Unexpected SAPI output format.")
        count = source.getnframes()
        pcm = source.readframes(count)
        if not count or len(pcm) != 2 * count:
            raise ValueError("Incomplete narration.")
        return pcm
