"""Primeira decisão do projeto. O plugin usa stdin do Python isolado, sem shell."""
import json
import os
from pathlib import Path
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from baliza import preference


def decide(root, answer):
    if not isinstance(answer, str):
        raise ValueError("use --apply com --answer e a resposta literal")
    choice = preference.update(root, answer=answer, first_only=True)
    result = dict(status=choice["status"], file=preference.FILE, applied=False)
    if choice["status"] == "yes":
        from baliza.integration import initialize
        from baliza.placement import guidance
        result.update(initialize(root))
        result["layout"] = guidance(root)
    return result


def respond(root, answer):
    """Só as respostas curtas à oferta explícita chegam pela ponte dos clientes."""
    if preference.state(root)["status"] != "ask":
        return "Baliza · A preferência já foi definida. Preserve-a e continue o pedido original."
    if not isinstance(answer, str) or len(answer) > 512 or "\n" in answer or "\r" in answer:
        return ""
    if preference._classify(answer) == "custom":
        # Uma mensagem livre também pode ser uma tarefa nova. Não persista a conversa.
        return ("Baliza · Nenhuma integração automática. Respeite as condições do usuário. "
                "Não use comandos para registrar uma resposta ambígua.")
    try:
        choice = decide(root, answer)
    except (ValueError, OSError, RuntimeError):
        if preference.state(root)["status"] == "yes":
            return ("Baliza · Sim registrado, mas a integração não foi confirmada. "
                    "Preserve os arquivos existentes e informe a pendência. Não repita o comando.")
        raise
    if choice["status"] != "yes":
        # Não indexe fontes nem abra arquivos após uma recusa.
        with os.scandir(root) as entries:
            empty = all(item.name in {".baliza", ".git"} and item.is_dir(follow_symlinks=False)
                        for item in entries)
        if empty:
            return ("Baliza · Preferência salva, sem integração. A pasta não contém arquivos do projeto. "
                    "Se o pedido exige código existente, peça a pasta correta agora, sem buscar. "
                    "Se o pedido é criar do zero, comece aqui.")
        return "Baliza · Preferência salva. Continue o pedido original sem integrar nem perguntar novamente."
    if not choice["files"] and not choice["skipped"]:
        return ("Baliza · Mapa criado. A varredura não encontrou fontes. Se pediram código existente, "
                "pare e peça a pasta correta agora, sem novas buscas. Se pediram criação, comece o projeto "
                "em pastas por responsabilidade.")
    return ("Baliza · Integração concluída. Retome o pedido original no código do projeto. "
            "Não precisa conferir .baliza/. " + choice["layout"])


if __name__ == "__main__":
    raw = sys.stdin.buffer.read(4097)
    if len(sys.argv) != 2 or len(raw) > 4096:
        raise SystemExit(2)
    project = Path(sys.argv[1])
    if not project.is_absolute() or project.resolve(strict=True) != project or not project.is_dir():
        raise SystemExit(2)
    result = respond(project, json.loads(raw))
    print(json.dumps({"hookSpecificOutput": {"additionalContext": result}}))
