import json
import subprocess
import sys
import tempfile
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from core.registry import get_domain
from core.services import bulk_load


class Command(BaseCommand):
    help = "Load synthetic demo data (tools/synth.py expected.json) through the audited bulk load."

    def add_arguments(self, parser):
        parser.add_argument("--expected", type=Path, help="an existing expected.json; default: run tools/synth.py")
        parser.add_argument("--seed", type=int, default=7)
        parser.add_argument("--zones", type=int, default=2)
        parser.add_argument("--rows", type=int, default=40)

    def handle(self, *args, **o):
        if o["expected"]:
            exp = json.loads(o["expected"].read_text(encoding="utf-8"))
        else:
            with tempfile.TemporaryDirectory() as tmp:
                synth = Path(settings.BASE_DIR) / "tools" / "synth.py"
                r = subprocess.run([sys.executable, str(synth), str(settings.GRADATIM_DOMAIN), tmp,
                                    "--seed", str(o["seed"]), "--zones", str(o["zones"]), "--rows", str(o["rows"])],
                                   capture_output=True, text=True)
                if r.returncode:
                    raise CommandError(r.stderr.strip() or "synth.py failed")
                exp = json.loads((Path(tmp) / "expected.json").read_text(encoding="utf-8"))
        dom = get_domain()

        def node_id(triple):
            category, code, zone = triple[:3]
            return dom.compose_id(code, zone, category)

        nodes = [{"category": c, "code": code, "zone": z, "attrs": attrs} for c, code, z, attrs in exp["nodes"]]
        edges = [(node_id(a), node_id(b)) for a, b in exp["edges"]]
        res = bulk_load(nodes, edges, actor="seed_demo", audit="summary")
        self.stdout.write(self.style.SUCCESS(
            f"created {res.created_nodes} nodes, updated {res.updated_nodes}, created {res.created_edges} edges"))
