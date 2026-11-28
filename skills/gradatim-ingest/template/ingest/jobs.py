"""The database job queue: submit, claim with SKIP LOCKED, heartbeat, reap, cancel and run."""
from __future__ import annotations

import logging
import os
import socket
import threading
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.db import connection, transaction
from django.utils import timezone

from core import integrity
from core.graph import get_graph
from core.registry import get_domain
from ingest import exporter, importer
from ingest.cleaner import clean_file
from ingest.models import FINISHED, RUNNING, STAGES, TRANSITIONS, Job, JobIssue

log = logging.getLogger(__name__)
S = Job.Status
HEARTBEAT_SECONDS = float(os.environ.get("GRADATIM_JOB_HEARTBEAT_SECONDS", "5"))
STALE_AFTER = timedelta(seconds=float(os.environ.get("GRADATIM_JOB_STALE_SECONDS", "120")))
MAX_ATTEMPTS = int(os.environ.get("GRADATIM_JOB_MAX_ATTEMPTS", "3"))


class IllegalTransition(Exception):
    pass


class Lost(Exception):
    """Another actor (the reaper, a cancel) moved the job; this worker no longer owns it."""


def job_dir() -> Path:
    d = Path(os.environ.get("GRADATIM_INGEST_DIR") or Path(settings.BASE_DIR) / "var" / "ingest")
    d.mkdir(parents=True, exist_ok=True)
    return d


def worker_name(prefix: str = "") -> str:
    return f"{prefix}{socket.gethostname()}:{os.getpid()}:{threading.get_ident()}"


def advance(job: Job, to: str, **fields) -> None:
    """Compare-and-set one status change from the TRANSITIONS table. Raises Lost if the job moved meanwhile."""
    if to not in TRANSITIONS[job.status]:
        raise IllegalTransition(f"{job.status} -> {to}")
    qs = Job.objects.filter(pk=job.pk, status=job.status)
    if job.status != S.PENDING:
        qs = qs.filter(worker=job.worker)
    if to in FINISHED:
        fields.setdefault("finished_at", timezone.now())
    if not qs.update(status=to, **fields):
        raise Lost(f"job {job.pk} is no longer {job.status} on {job.worker or 'the queue'}")
    job.status = to
    for k, v in fields.items():
        setattr(job, k, v)


def submit_import(path: Path, name: str, options: importer.Options, user: str) -> Job:
    return Job.objects.create(kind=Job.Kind.IMPORT, input_path=str(path), input_name=name, created_by=user,
                              options={"mode": options.mode, "zone": options.zone, "dry_run": options.dry_run,
                                       "audit": options.audit})


def submit_export(user: str) -> Job:
    return Job.objects.create(kind=Job.Kind.EXPORT, created_by=user)


def request_cancel(job: Job) -> Job:
    if job.status == S.PENDING:
        try:
            advance(job, S.CANCELLED, message="cancelled before it started")
            return job
        except Lost:
            job.refresh_from_db()
    if job.is_running:
        Job.objects.filter(pk=job.pk).update(cancel_requested=True)
        job.cancel_requested = True
    return job


def claim(worker: str, job_id=None) -> Job | None:
    """Take the oldest pending job. SKIP LOCKED lets concurrent workers pass over a row another one holds."""
    with transaction.atomic():
        qs = Job.objects.select_for_update(skip_locked=True).filter(status=S.PENDING).order_by("created_at")
        if job_id is not None:
            qs = qs.filter(pk=job_id)
        job = qs.first()
        if job is None:
            return None
        now = timezone.now()
        job.status, job.worker, job.attempts = STAGES[job.kind][0], worker, job.attempts + 1
        job.heartbeat_at = now
        job.started_at = job.started_at or now
        job.save(update_fields=["status", "worker", "attempts", "heartbeat_at", "started_at"])
    return job


def reap(now=None) -> list[str]:
    """Requeue running jobs whose worker stopped beating, or fail them after MAX_ATTEMPTS."""
    now = now or timezone.now()
    reaped = []
    for job in Job.objects.filter(status__in=RUNNING, heartbeat_at__lt=now - STALE_AFTER):
        if job.cancel_requested:
            to, fields = S.CANCELLED, {"message": "cancelled; its worker stopped"}
        elif job.attempts < MAX_ATTEMPTS:
            to, fields = S.PENDING, {"message": f"requeued: worker {job.worker} stopped beating"}
        else:
            to, fields = S.FAILED, {"error": f"worker stopped beating {job.attempts} times"}
        try:
            advance(job, to, **fields)
        except Lost:
            continue
        if to == S.PENDING:
            Job.objects.filter(pk=job.pk).update(worker="")
        reaped.append(str(job.pk))
        log.warning("reaped job %s -> %s", job.pk, to)
    return reaped


class Control:
    """State shared between the thread running a job and its heartbeat thread."""

    def __init__(self):
        self.progress = 0
        self.message = ""
        self.cancel = threading.Event()
        self.lost = threading.Event()

    def report(self, done: int, total: int, what: str) -> None:
        self.progress = int(100 * done / total) if total else 100
        self.message = f"{what} {done} of {total}"

    def stopping(self) -> bool:
        return self.cancel.is_set() or self.lost.is_set()


class Heartbeat(threading.Thread):
    """Writes progress and liveness on its own connection, so it shows even while the job's transaction is open."""

    def __init__(self, job: Job, control: Control, interval: float):
        super().__init__(daemon=True, name=f"heartbeat-{job.pk}")
        self.job_id, self.worker, self.control, self.interval = job.pk, job.worker, control, interval
        self.done = threading.Event()

    def beat(self) -> None:
        c = self.control
        alive = Job.objects.filter(pk=self.job_id, worker=self.worker, status__in=RUNNING).update(
            heartbeat_at=timezone.now(), progress=c.progress, message=c.message[:255])
        if not alive:
            c.lost.set()
        elif Job.objects.filter(pk=self.job_id, cancel_requested=True).exists():
            c.cancel.set()

    def run(self):
        try:
            while not self.done.wait(self.interval):
                self.beat()
        finally:
            connection.close()

    def stop(self):
        self.done.set()
        self.join()


def health() -> dict:
    r = integrity.run_all()
    return {**{k: len(getattr(r, k)) for k in r.PROBLEMS}, "roots_per_zone": r.roots_per_zone, "ok": r.ok}


def save_issues(job: Job, issues) -> None:
    JobIssue.objects.bulk_create([JobIssue(job=job, row=i.row, column=i.column or "", code=i.code,
                                           severity=i.severity, message=i.message) for i in issues],
                                 batch_size=1000)


def _check(control: Control) -> None:
    if control.lost.is_set():
        raise Lost("ownership lost")
    if control.cancel.is_set():
        raise importer.Cancelled()


def _run_import(job: Job, control: Control) -> None:
    dom = get_domain()
    opts = importer.Options(**job.options)
    job.health_before = health()
    Job.objects.filter(pk=job.pk).update(health_before=job.health_before)
    clean = clean_file(job.input_path, dom)
    save_issues(job, clean.issues)
    if not clean.ok:
        errors = [i.message for i in clean.issues if i.severity == "error"]
        advance(job, S.FAILED, error="the sheet cannot be imported: " + "; ".join(errors))
        return
    plan = importer.plan_rows(clean.rows, dom, opts.zone)
    _check(control)
    advance(job, S.IMPORTING, message=f"{len(plan.rows)} rows to import")
    try:
        rep = importer.load(plan, opts, get_graph(), actor=job.created_by,
                            progress=lambda d, t: control.report(d, t, "rows"), cancelled=control.stopping)
    except importer.Cancelled as e:
        if control.lost.is_set():
            raise Lost("ownership lost") from None
        rep = e.args[0]
        save_issues(job, rep.issues)
        kept = not (opts.dry_run or opts.mode == "replace_zone")
        advance(job, S.CANCELLED, counts={**rep.counts(), "blank_rows": clean.blank_rows,
                                          "summary_rows": clean.summary_rows},
                group_key=rep.group_key if kept else "",
                message="cancelled; finished chunks stay imported" if kept else "cancelled; nothing was written")
        return
    save_issues(job, rep.issues)
    advance(job, S.VALIDATING, progress=100, message="checking graph integrity")
    after = None if opts.dry_run else health()
    counts = {**rep.counts(), "blank_rows": clean.blank_rows, "summary_rows": clean.summary_rows,
              "other_zone_rows": plan.skipped_other_zones}
    advance(job, S.DONE, counts=counts, health_after=after, group_key="" if opts.dry_run else rep.group_key,
            message="dry run: nothing was written" if opts.dry_run else "imported")


def _run_export(job: Job, control: Control) -> None:
    out = job_dir() / f"export-{job.pk}.xlsx"

    def progress(done, total):
        control.report(done, total, "paths")
        _check(control)

    rep = exporter.export_graph(out, get_graph(), get_domain(), progress=progress)
    save_issues(job, rep.issues)
    advance(job, S.DONE, output_path=str(out), counts=rep.counts(), progress=100,
            message="exported" if rep.lossless else "exported with losses; see issues")


RUNNERS = {Job.Kind.IMPORT: _run_import, Job.Kind.EXPORT: _run_export}


def run_job(job: Job, heartbeat_interval: float | None = HEARTBEAT_SECONDS) -> Job:
    """Run a claimed job to a finished state. Never raises for a job's own failure; the job records it.

    One beat runs first on this thread, so a cancel requested before the start takes effect at once.
    `heartbeat_interval=None` skips the background thread (for callers inside an open transaction).
    """
    control = Control()
    beat = Heartbeat(job, control, heartbeat_interval)
    beat.beat()
    if heartbeat_interval:
        beat.start()
    try:
        JobIssue.objects.filter(job=job).delete()
        RUNNERS[job.kind](job, control)
    except Lost as e:
        log.warning("job %s: %s", job.pk, e)
    except importer.Cancelled:
        try:
            advance(job, S.CANCELLED, message="cancelled")
        except Lost:
            pass
    except Exception as e:
        log.exception("job %s failed", job.pk)
        try:
            advance(job, S.FAILED, error=f"{type(e).__name__}: {e}")
        except (Lost, IllegalTransition):
            pass
    finally:
        if heartbeat_interval:
            beat.stop()
    job.refresh_from_db()
    return job


def run_inline(job: Job) -> None:
    """DEBUG convenience: run a just-submitted job in a thread of the web process, after the submit commits."""
    def target():
        try:
            claimed = claim(worker_name("inline:"), job_id=job.pk)
            if claimed:
                run_job(claimed)
        finally:
            connection.close()

    transaction.on_commit(lambda: threading.Thread(target=target, daemon=True).start())
