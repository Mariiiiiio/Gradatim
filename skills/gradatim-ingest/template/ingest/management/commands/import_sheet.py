from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from ingest import jobs
from ingest.importer import Options
from ingest.models import Job

SHOWN_ISSUES = 20


class Command(BaseCommand):
    help = "Import a spreadsheet through the same job pipeline as the web upload, in this process."

    def add_arguments(self, parser):
        parser.add_argument("file", type=Path)
        parser.add_argument("--dry-run", action="store_true", help="check everything, write nothing")
        parser.add_argument("--zone", help="import only the rows of this zone")
        parser.add_argument("--replace-zone", action="store_true", help="delete the zone's nodes first (needs --zone)")
        parser.add_argument("--audit", default="summary", choices=["full", "summary", "none"])
        parser.add_argument("--actor", default="import_sheet")

    def handle(self, *args, file, dry_run, zone, replace_zone, audit, actor, **opts):
        if not file.is_file():
            raise CommandError(f"{file} does not exist")
        try:
            options = Options(mode="replace_zone" if replace_zone else "append", zone=zone, dry_run=dry_run,
                              audit=audit)
        except ValueError as e:
            raise CommandError(str(e)) from None
        with transaction.atomic():
            job = jobs.submit_import(file.resolve(), file.name, options, actor)
            job = jobs.claim(jobs.worker_name("cli:"), job_id=job.pk)
        job = jobs.run_job(job)
        for k, v in job.counts.items():
            self.stdout.write(f"{k}: {v}")
        if job.health_after:
            self.stdout.write(f"health after: {job.health_after}")
        issues = list(job.issues.all()[:SHOWN_ISSUES + 1])
        for i in issues[:SHOWN_ISSUES]:
            self.stdout.write(f"  row {i.row or '-'} {i.severity} {i.code}: {i.message}")
        if len(issues) > SHOWN_ISSUES:
            self.stdout.write(f"  ... {job.issues.count() - SHOWN_ISSUES} more; see the job page")
        if job.status != Job.Status.DONE:
            raise CommandError(f"job {job.pk} {job.status}: {job.error or job.message}")
        self.stdout.write(self.style.SUCCESS(f"job {job.pk} {job.status}: {job.message}"))
