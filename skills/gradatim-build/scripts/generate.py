"""Assemble a Gradatim project from a domain.yaml and the module templates.

usage: python generate.py --domain D.yaml --out DIR --db {mysql,postgresql}
                          [--modules core,ingest,assistant] [--assistant-external]
                          [--deploy {docker,local}] [--force]

The generated code is static. The generator copies templates, copies the domain
file, writes gradatim/modules.py and merges requirements. Same inputs give a
byte-identical tree.
"""
from __future__ import annotations

import argparse
import importlib.util
import re
import shutil
import sys
from pathlib import Path

SKILLS = Path(__file__).resolve().parents[2]
DOMAIN_PY = SKILLS / "gradatim-domain" / "scripts" / "domain.py"
SCHEMA = SKILLS / "gradatim-domain" / "domain.schema.json"
SYNTH = SKILLS / "gradatim-verify" / "scripts" / "synth.py"
VERIFY = SKILLS / "gradatim-verify" / "template" / "verify"
DEPLOY_RENDER = SKILLS / "gradatim-deploy" / "scripts" / "render.py"
KNOWN_MODULES = ("core", "ingest", "assistant")
# Not generated: the repo, secrets, the local venv, and local-mode ingest uploads and exports.
KEEP_ON_FORCE = {".git", ".env", ".venv", "var"}
SKIP_NAMES = {"__pycache__", ".DS_Store"}
SKIP_SUFFIXES = {".pyc", ".pyo"}
VERIFY_TEST = re.compile(r"^test_.*_(?P<module>[a-z]+)\.py$")


class GenerateError(Exception):
    pass


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def load_domain(path: Path):
    mod = load_module("gradatim_domain", DOMAIN_PY)
    try:
        return mod.load(path)
    except mod.DomainError as e:
        raise GenerateError(f"invalid domain config {path}: {e}") from None
    except OSError as e:
        raise GenerateError(f"cannot read domain config: {e}") from None


def parse_modules(raw: str) -> list[str]:
    mods = [m.strip() for m in raw.split(",") if m.strip()]
    unknown = sorted(set(mods) - set(KNOWN_MODULES))
    if unknown:
        raise GenerateError(f"unknown modules {unknown}; choose from {list(KNOWN_MODULES)}")
    return [m for m in KNOWN_MODULES if m == "core" or m in mods]


def files_under(root: Path):
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root)
        if p.is_file() and not SKIP_NAMES & set(rel.parts) and p.suffix not in SKIP_SUFFIXES:
            yield rel


def copy_tree(src: Path, dst: Path, accept=lambda rel: True, requirements: set | None = None):
    for rel in files_under(src):
        if not accept(rel):
            continue
        if rel == Path("requirements.txt") and requirements is not None:
            requirements.update(line.strip() for line in (src / rel).read_text().splitlines() if line.strip())
            continue
        target = dst / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src / rel, target)


def prepare_out(out: Path, force: bool) -> None:
    if out.exists() and any(out.iterdir()):
        if not force:
            raise GenerateError(f"{out} is not empty; pass --force to replace the generated files")
        if not (out / "gradatim" / "modules.py").exists():
            raise GenerateError(f"{out} does not look like a generated Gradatim project; refusing to wipe it")
        for p in out.iterdir():
            if p.name in KEEP_ON_FORCE:
                continue
            shutil.rmtree(p) if p.is_dir() and not p.is_symlink() else p.unlink()
    out.mkdir(parents=True, exist_ok=True)


def modules_py(modules: list[str], assistant_external: bool, db: str) -> str:
    return (
        "MODULES = [" + ", ".join(f'"{m}"' for m in modules) + "]\n"
        f"ASSISTANT_EXTERNAL = {assistant_external}\n"
        f'DB_ENGINE_DEFAULT = "{db}"\n'
    )


def generate(domain: Path, out: Path, db: str, modules: list[str], assistant_external: bool,
             deploy: str, force: bool) -> list[str]:
    dom = load_domain(domain)
    notes = []
    prepare_out(out, force)
    requirements: set[str] = set()
    copy_tree(SKILLS / "gradatim-core" / "template", out, requirements=requirements)
    for m in modules[1:]:
        tpl = SKILLS / f"gradatim-{m}" / "template"
        if not tpl.is_dir():
            notes.append(f"skipped module {m}: {tpl} does not exist yet")
            modules = [x for x in modules if x != m]
            continue
        copy_tree(tpl, out, requirements=requirements)

    def verify_accepts(rel: Path) -> bool:
        hit = VERIFY_TEST.match(rel.name)
        return hit is None or hit["module"] in modules

    copy_tree(VERIFY, out / "verify", accept=verify_accepts)
    (out / "tools").mkdir(exist_ok=True)
    shutil.copyfile(SYNTH, out / "tools" / "synth.py")
    shutil.copyfile(DOMAIN_PY, out / "core" / "domain.py")
    shutil.copyfile(SCHEMA, out / "core" / "domain.schema.json")
    shutil.copyfile(domain, out / "domain.yaml")
    (out / "gradatim" / "modules.py").write_text(modules_py(modules, assistant_external, db))

    deploy_mod = load_module("gradatim_deploy_render", DEPLOY_RENDER)
    target = deploy_mod.Target(db=db, modules=tuple(modules), mode=deploy, assistant_external=assistant_external)
    written = deploy_mod.render(out, target, requirements)
    notes.append(f"deploy files ({deploy}): {', '.join(str(p) for p in written)}")
    (out / "requirements.txt").write_text("\n".join(sorted(requirements, key=str.lower)) + "\n")
    notes.insert(0, f"generated {dom.name} ({', '.join(modules)}) for {db} in {out}")
    return notes


def next_steps(out: Path, db: str, modules: list[str], deploy: str) -> str:
    if deploy == "docker":
        return f"""
next steps:
  cd {out}
  cp .env.example .env               # then replace every change-me value
  docker compose up -d --build       # db, one-shot setup (migrate, cache table, read-only role), web{', worker' if 'ingest' in modules else ''}
  docker compose exec web python manage.py createsuperuser
  open http://localhost:8000/        # DEPLOY.md has the production checklist"""
    role = ("\n  # the assistant's SELECT-only account (ASSISTANT_DB_USER) is created by setup_readonly_role on start;"
            "\n  # DB_USER needs the right to create accounts, or set ASSISTANT_SETUP_ROLE=0 and let a DBA create it"
            if "assistant" in modules else "")
    return f"""
next steps:
  cd {out}
  cp .env.example .env               # point DB_* at your own {db} server; the database must exist
  ./run_local.sh                     # Windows: powershell -ExecutionPolicy Bypass -File run_local.ps1{role}
  .venv/bin/python manage.py createsuperuser
  .venv/bin/python manage.py test verify   # oracle and guardrail tests, on the real database"""


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Generate a Gradatim project from a domain.yaml")
    ap.add_argument("--domain", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--db", required=True, choices=["mysql", "postgresql"])
    ap.add_argument("--modules", default="core")
    ap.add_argument("--assistant-external", action="store_true",
                    help="add the external chat track: a Direct Line token endpoint for an outside bot (default: closed network)")
    ap.add_argument("--deploy", choices=["docker", "local"], default="docker")
    ap.add_argument("--force", action="store_true",
                    help="replace the contents of a non-empty --out (keeps .git, .env, .venv and var)")
    a = ap.parse_args(argv)
    try:
        modules = parse_modules(a.modules)
        if a.assistant_external and "assistant" not in modules:
            raise GenerateError("--assistant-external needs the assistant module (--modules ...,assistant)")
        notes = generate(a.domain, a.out.resolve(), a.db, modules, a.assistant_external, a.deploy, a.force)
    except GenerateError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    for n in notes:
        print(n)
    print(next_steps(a.out, a.db, modules, a.deploy))
    return 0


if __name__ == "__main__":
    sys.exit(main())
