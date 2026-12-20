"""First project decision. The plugin uses isolated Python stdin without a shell."""
import json
from pathlib import Path
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from baliza import preference


def decide(root, answer):
    if not isinstance(answer, str):
        raise ValueError("use --apply with --answer and the literal reply")
    choice = preference.update(root, answer=answer, first_only=True)
    result = dict(status=choice["status"], file=choice["file"], applied=False)
    if choice["status"] == "yes":
        from baliza.integration import initialize
        from baliza.placement import guidance
        language = preference.documentation_language(answer)
        result.update(initialize(root, language=language))
        result["layout"] = guidance(root)
    return result


def respond(root, answer):
    """Only short answers to the explicit offer pass through the client bridge."""
    if preference.state(root)["status"] != "ask":
        return ""
    if not isinstance(answer, str) or len(answer) > 512 or "\n" in answer or "\r" in answer:
        return ""
    if preference._classify(answer) == "custom":
        # The agent interprets the reply. The plugin never persists an uncertain answer.
        return ("Baliza · No choice recorded. Interpret the reply in context. "
                "Only an unambiguous, unconditional decision to the integration offer may be recorded "
                "as canonical Yes, No, or Later via preference. Respect conditions; if unclear, do not integrate. "
                "Never ask the user to run commands.")
    try:
        choice = decide(root, answer)
    except (ValueError, OSError, RuntimeError):
        if preference.state(root)["status"] == "yes":
            return ("Baliza · Approval recorded, but integration was not confirmed. "
                    "Preserve existing files and report the pending step. Do not repeat the command.")
        raise
    if choice["status"] != "yes":
        # A refusal ends at the preference, without listing the folder or guiding the AI.
        return ""
    if not choice["files"] and not choice["skipped"]:
        return ("Baliza · Map created. The scan found no source files. If the user asked to change existing code, "
                "stop and ask for the correct folder without further searches. If they asked for a new project, "
                "start it in folders grouped by responsibility.")
    return ("Baliza · Integration completed. Resume the original task in the project. "
            "There is no need to inspect .baliza/. " + choice["layout"])


if __name__ == "__main__":
    raw = sys.stdin.buffer.read(4097)
    if len(sys.argv) != 2 or len(raw) > 4096:
        raise SystemExit(2)
    project = Path(sys.argv[1])
    if not project.is_absolute() or project.resolve(strict=True) != project or not project.is_dir():
        raise SystemExit(2)
    result = respond(project, json.loads(raw))
    print(json.dumps({"hookSpecificOutput": {"additionalContext": result}}))
