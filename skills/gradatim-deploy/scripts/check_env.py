"""Fail when a generated project reads an environment variable that its .env.example does not document.

usage: python check_env.py PROJECT_DIR
"""
import re
import sys
from pathlib import Path

READS = [
    re.compile(r"""\benv(?:_bool)?\(\s*["']([A-Z][A-Z0-9_]*)["']"""),
    re.compile(r"""environ(?:\.get)?[(\[]\s*["']([A-Z][A-Z0-9_]*)["']"""),
    re.compile(r"""\$\{([A-Z][A-Z0-9_]*):?[-?]"""),
    re.compile(r"""\$env:([A-Z][A-Z0-9_]*)"""),
]
SOURCES = ("*.py", "*.sh", "*.ps1", "docker-compose.yml")
SKIP_DIRS = {"verify", ".venv", "venv", "__pycache__"}
NOT_SETTINGS = {"DJANGO_SETTINGS_MODULE", "PYTHON", "PYTHONUNBUFFERED", "OS", "COMPOSE_PROJECT_NAME"}
DOCUMENTED = re.compile(r"^#?\s*([A-Z][A-Z0-9_]*)=", re.M)
# Settings that matter only with a feature; a project without it need not document them. Value: text in modules.py.
FEATURE_PREFIXES = {"ASSISTANT_": '"assistant"', "DIRECTLINE_": "ASSISTANT_EXTERNAL = True"}


def read_names(root: Path) -> dict[str, set[str]]:
    found: dict[str, set[str]] = {}
    for pattern in SOURCES:
        for path in root.rglob(pattern):
            rel = path.relative_to(root)
            if SKIP_DIRS & set(rel.parts) or rel == Path("tools/synth.py"):
                continue
            text = path.read_text(errors="replace")
            for rx in READS:
                for name in rx.findall(text):
                    found.setdefault(name, set()).add(str(rel))
    return found


def main(argv) -> int:
    root = Path(argv[1])
    documented = set(DOCUMENTED.findall((root / ".env.example").read_text()))
    installed = (root / "gradatim" / "modules.py").read_text()
    absent = tuple(prefix for prefix, marker in FEATURE_PREFIXES.items() if marker not in installed)
    missing = {n: files for n, files in read_names(root).items()
               if n not in documented | NOT_SETTINGS and not (absent and n.startswith(absent))}
    for name, files in sorted(missing.items()):
        print(f"{name} is read by {', '.join(sorted(files))} but missing from .env.example")
    print(f"{len(documented)} variables documented, {len(missing)} undocumented")
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
