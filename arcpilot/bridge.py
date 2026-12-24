"""Read-only client readiness check. Do not print local project details."""
import json
import os
import shutil
import subprocess


def doctor():
    cli = os.getenv("EDA_CLI") or shutil.which("lceda-pro") or shutil.which("easyeda-pro")
    if not cli:
        return {"ready": False, "error": "CLI_NOT_FOUND"}
    try:
        raw = subprocess.run(
            [cli, "doctor"], capture_output=True, check=True, timeout=15
        ).stdout
        reply = json.loads(raw.decode("utf-8-sig"))
    except subprocess.TimeoutExpired:
        return {"ready": False, "error": "CLI_TIMEOUT"}
    except (OSError, subprocess.CalledProcessError):
        return {"ready": False, "error": "CLI_FAILED"}
    except ValueError:
        return {"ready": False, "error": "INVALID_REPLY"}

    if (not isinstance(reply, dict) or reply.get("ok") is not True
            or not isinstance(reply.get("value"), dict)):
        return {"ready": False, "error": "INVALID_REPLY"}
    checks = {k: reply["value"].get(k) is True
              for k in ("connected", "versionMatch", "resultChannel")}
    return {"ready": all(checks.values()), **checks}
