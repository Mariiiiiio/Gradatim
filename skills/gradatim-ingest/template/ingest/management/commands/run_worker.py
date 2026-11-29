import signal
import threading

from django.core.management.base import BaseCommand
from django.db import close_old_connections

from ingest import jobs


class Command(BaseCommand):
    help = "Run queued import and export jobs. Reaps jobs whose worker stopped beating."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", help="drain the queue, then exit (for cron or schedulers)")
        parser.add_argument("--poll", type=float, default=2.0, help="seconds between polls of an empty queue")

    def handle(self, *args, once=False, poll=2.0, **opts):
        stop = threading.Event()
        previous = {sig: signal.signal(sig, lambda *_: stop.set()) for sig in (signal.SIGTERM, signal.SIGINT)}
        try:
            self.loop(stop, once, poll)
        finally:
            for sig, handler in previous.items():
                signal.signal(sig, handler)

    def loop(self, stop, once, poll):
        name = jobs.worker_name("worker:")
        self.stdout.write(f"worker {name} started")
        ran = 0
        while not stop.is_set():
            close_old_connections()
            for job_id in jobs.reap():
                self.stdout.write(f"reaped {job_id}")
            job = jobs.claim(name)
            if job is not None:
                job = jobs.run_job(job)
                ran += 1
                self.stdout.write(f"{job.kind} {job.pk}: {job.status} {job.message or job.error}")
                continue
            if once:
                break
            stop.wait(poll)
        self.stdout.write(f"worker {name} stopped after {ran} jobs")
