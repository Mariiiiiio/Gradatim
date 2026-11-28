from django.core.management.base import BaseCommand, CommandError

from core.integrity import run_all


class Command(BaseCommand):
    help = "Check the graph for cycles, orphans, hierarchy violations and unknown categories."

    def handle(self, *args, **opts):
        r = run_all()
        for name in r.PROBLEMS:
            items = getattr(r, name)
            self.stdout.write(f"{name}: {len(items)}")
            for item in items[:20]:
                self.stdout.write(f"  {item}")
            if len(items) > 20:
                self.stdout.write(f"  ... and {len(items) - 20} more")
        self.stdout.write(f"roots_per_zone: {r.roots_per_zone}")
        if not r.ok:
            raise CommandError(f"{r.problem_count} integrity problems", returncode=1)
        self.stdout.write(self.style.SUCCESS("integrity ok"))
