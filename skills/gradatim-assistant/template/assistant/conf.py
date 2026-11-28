"""Settings the assistant adds to the project. Called from gradatim/settings.py with its globals."""
import copy
import os

READONLY_ALIAS = "assistant_ro"
ASK_PATH = "/api/assistant/ask"


def configure(s: dict) -> None:
    default = s["DATABASES"]["default"]
    ro = copy.deepcopy(default)
    ro.update({
        "USER": os.environ.get("ASSISTANT_DB_USER", "gradatim_ro"),
        "PASSWORD": os.environ.get("ASSISTANT_DB_PASSWORD", ""),
        # Tests point this alias at the test database but keep its own SELECT-only account.
        "TEST": {**default.get("TEST", {}), "MIRROR": "default"},
    })
    s["DATABASES"][READONLY_ALIAS] = ro
    s["DATABASE_ROUTERS"] = [*s.get("DATABASE_ROUTERS", []), "assistant.readonly.ReadOnlyRouter"]
    s["GRADATIM_SELF_AUTHENTICATED_PATHS"] = (*s.get("GRADATIM_SELF_AUTHENTICATED_PATHS", ()), ASK_PATH)
    s["ASSISTANT_API_KEY"] = os.environ.get("ASSISTANT_API_KEY", "")
    s["DIRECTLINE_SECRET"] = os.environ.get("DIRECTLINE_SECRET", "")
    s["DIRECTLINE_TOKEN_URL"] = os.environ.get(
        "DIRECTLINE_TOKEN_URL", "https://directline.botframework.com/v3/directline/tokens/generate")
