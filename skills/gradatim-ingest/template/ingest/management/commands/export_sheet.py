from pathlib import Path

from django.core.management.base import BaseCommand

from core.graph import get_graph
from core.registry import get_domain
from ingest.exporter import DEFAULT_MAX_ROWS, export_graph


class Command(BaseCommand):
    help = "Write the graph as a spreadsheet in the import layout, one row per root-to-sink path."

    def add_arguments(self, parser):
        parser.add_argument("out", type=Path)
        parser.add_argument("--max-rows", type=int, default=DEFAULT_MAX_ROWS)

    def handle(self, *args, out, max_rows, **opts):
        rep = export_graph(out, get_graph(), get_domain(), max_rows=max_rows)
        for k, v in rep.counts().items():
            self.stdout.write(f"{k}: {v}")
        for i in rep.issues:
            self.stdout.write(f"  {i.code}: {i.message}")
        style = self.style.SUCCESS if rep.lossless else self.style.WARNING
        self.stdout.write(style(f"wrote {rep.rows} rows to {out}"))
