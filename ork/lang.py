"""Language selection for the CLI, installer and viewer."""
import os
import sys

STATUS = dict(basarili="succeeded", basarisiz="failed", bekliyor="waiting", cakisma="conflict")


def lang():
    try:
        override = os.environ.get("ORK_LANG")
        if override in ("tr", "en"):
            return override
        if sys.platform == "win32":
            import ctypes
            if ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3ff == 0x1f:
                return "tr"
        else:
            for key in ("LC_ALL", "LC_MESSAGES", "LANG"):
                locale = os.environ.get(key)
                if locale:
                    return "tr" if locale.lower().startswith("tr") else "en"
    except Exception:
        pass
    return "en"


def t(tr, en):
    return tr if lang() == "tr" else en


# This warning is also a persistent deduplication key.
REVIEW_WARNING = "Bağımsız inceleme yapılamadı, aynı model inceledi"


def issue_text(message):
    if message == REVIEW_WARNING:
        return t(REVIEW_WARNING, "Independent review was unavailable. The same model reviewed the changes.")
    return message
