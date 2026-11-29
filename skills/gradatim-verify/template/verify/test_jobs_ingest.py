"""The database job queue: SKIP LOCKED claims, cancel mid-run, stale reaping, and the worker command."""
import os
import shutil
import tempfile
import threading
import time
from datetime import timedelta
from io import StringIO
from pathlib import Path
from unittest import mock

from django.core.management import call_command
from django.db import connection, transaction
from django.test import TestCase, TransactionTestCase
from django.utils import timezone

from core import services
from core.models import ChangeLog, Node
from core.registry import get_domain
from ingest import importer, jobs
from ingest.models import Job
from verify.test_oracle_core import run_synth


class TempDirMixin:
    def setUp(self):
        super().setUp()
        self.tmp = Path(tempfile.mkdtemp(prefix="gradatim-jobs-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        env = mock.patch.dict(os.environ, {"GRADATIM_INGEST_DIR": str(self.tmp / "jobs")})
        env.start()
        self.addCleanup(env.stop)

    def dataset(self, *args):
        exp = run_synth(self.tmp, "--seed", "5", *args)
        return self.tmp / "dataset.xlsx", exp


def in_thread(fn):
    def run():
        try:
            fn()
        finally:
            connection.close()
    t = threading.Thread(target=run)
    t.start()
    return t


class ClaimTest(TransactionTestCase):
    def test_skip_locked_passes_over_a_row_another_worker_holds(self):
        first, second = jobs.submit_export("t"), jobs.submit_export("t")
        Job.objects.filter(pk=second.pk).update(created_at=first.created_at + timedelta(seconds=1))
        locked, release = threading.Event(), threading.Event()

        def hold():
            with transaction.atomic():
                Job.objects.select_for_update().get(pk=first.pk)
                locked.set()
                release.wait(10)

        t = in_thread(hold)
        self.assertTrue(locked.wait(10))
        try:
            started = time.monotonic()
            got = jobs.claim("other-worker")
            waited = time.monotonic() - started
        finally:
            release.set()
            t.join()
        self.assertEqual(got.pk, second.pk)
        self.assertLess(waited, 5, "claim must not wait for the locked row")
        self.assertEqual(Job.objects.get(pk=first.pk).status, Job.Status.PENDING)

    def test_concurrent_workers_never_take_the_same_job(self):
        ids = sorted(jobs.submit_export("t").pk for _ in range(12))
        taken, lock, barrier = [], threading.Lock(), threading.Barrier(4)

        def work(name):
            def run():
                barrier.wait(10)
                while (job := jobs.claim(name)) is not None:
                    with lock:
                        taken.append(job.pk)
            return run

        for t in [in_thread(work(f"w{i}")) for i in range(4)]:
            t.join()
        self.assertEqual(sorted(taken), ids)
        self.assertEqual(Job.objects.filter(status=Job.Status.EXPORTING).count(), 12)


class CancelTest(TempDirMixin, TransactionTestCase):
    def test_a_pending_job_cancels_at_once(self):
        job = jobs.request_cancel(jobs.submit_export("t"))
        self.assertEqual(job.status, Job.Status.CANCELLED)
        self.assertIsNone(jobs.claim("w"))

    def test_cancel_mid_run_stops_after_the_running_chunk_and_keeps_finished_ones(self):
        path, _ = self.dataset("--zones", "2", "--rows", "15")
        job = jobs.claim("w", job_id=jobs.submit_import(path, "dataset.xlsx", importer.Options(), "t").pk)
        real = services.bulk_load
        calls = []

        def slow_load(*args, **kwargs):
            calls.append(1)
            if len(calls) == 2:
                in_thread(lambda: jobs.request_cancel(Job.objects.get(pk=job.pk))).join()
                time.sleep(0.5)
            return real(*args, **kwargs)

        with mock.patch.object(importer, "CHUNK_ROWS", 5), mock.patch.object(services, "bulk_load", slow_load):
            job = jobs.run_job(job, heartbeat_interval=0.02)
        self.assertEqual(job.status, Job.Status.CANCELLED, job.error)
        self.assertEqual(job.counts["rows_imported"], 10)
        self.assertIn("stay imported", job.message)
        self.assertGreater(Node.objects.count(), 0)

    def test_a_cancel_requested_before_the_start_writes_nothing(self):
        path, _ = self.dataset("--zones", "1", "--rows", "15")
        opts = importer.Options(mode="replace_zone", zone="Z1")
        job = jobs.claim("w", job_id=jobs.submit_import(path, "dataset.xlsx", opts, "t").pk)
        Job.objects.filter(pk=job.pk).update(cancel_requested=True)
        job = jobs.run_job(job, heartbeat_interval=None)
        self.assertEqual(job.status, Job.Status.CANCELLED)
        self.assertEqual(Node.objects.count(), 0)


class ReapTest(TestCase):
    def go_stale(self, job):
        Job.objects.filter(pk=job.pk).update(heartbeat_at=timezone.now() - jobs.STALE_AFTER - timedelta(seconds=1))

    def test_stale_jobs_are_requeued_until_attempts_run_out(self):
        job = jobs.submit_export("t")
        fresh = jobs.claim("busy", job_id=jobs.submit_export("t").pk)
        for attempt in range(1, jobs.MAX_ATTEMPTS + 1):
            held = jobs.claim(f"w{attempt}", job_id=job.pk)
            self.assertEqual(held.attempts, attempt)
            self.go_stale(held)
            self.assertEqual(jobs.reap(), [str(job.pk)])
            with self.assertRaises(jobs.Lost):
                jobs.advance(held, Job.Status.DONE)
        job.refresh_from_db()
        self.assertEqual(job.status, Job.Status.FAILED)
        self.assertIn("stopped beating", job.error)
        fresh.refresh_from_db()
        self.assertEqual(fresh.status, Job.Status.EXPORTING, "a job that still beats is left alone")

    def test_a_stale_job_with_a_cancel_request_ends_cancelled(self):
        job = jobs.claim("w", job_id=jobs.submit_export("t").pk)
        jobs.request_cancel(job)
        self.go_stale(job)
        jobs.reap()
        job.refresh_from_db()
        self.assertEqual(job.status, Job.Status.CANCELLED)

    def test_transitions_outside_the_table_are_refused(self):
        job = jobs.submit_export("t")
        with self.assertRaises(jobs.IllegalTransition):
            jobs.advance(job, Job.Status.DONE)
        job = jobs.claim("w", job_id=job.pk)
        jobs.advance(job, Job.Status.DONE)
        with self.assertRaises(jobs.IllegalTransition):
            jobs.advance(job, Job.Status.PENDING)


class WorkerTest(TempDirMixin, TransactionTestCase):
    def test_run_worker_once_imports_then_exports_and_records_health(self):
        path, exp = self.dataset("--zones", "2", "--rows", "30", "--messy")
        imp = jobs.submit_import(path, "dataset.xlsx", importer.Options(audit="full"), "t")
        out = jobs.submit_export("t")
        Job.objects.filter(pk=out.pk).update(created_at=imp.created_at + timedelta(seconds=1))
        log = StringIO()
        call_command("run_worker", "--once", stdout=log)
        imp.refresh_from_db()
        out.refresh_from_db()
        self.assertEqual(imp.status, Job.Status.DONE, imp.error)
        self.assertEqual((imp.counts["rows_rejected"], imp.counts["summary_rows"]), (0, 1))
        self.assertEqual(imp.counts["created_nodes"], len(exp["nodes"]))
        self.assertEqual(imp.health_before["cycles"], 0)
        self.assertTrue(imp.health_after["ok"], imp.health_after)
        self.assertTrue(ChangeLog.objects.filter(group_key=imp.group_key).exists())
        self.assertEqual(out.status, Job.Status.DONE, out.error)
        self.assertTrue(out.counts["lossless"])
        self.assertEqual(out.counts["rows"], sum(exp["upstream_path_count"].values()))
        self.assertTrue(Path(out.output_path).is_file())
        self.assertIn("stopped after 2 jobs", log.getvalue())

    def test_a_sheet_without_its_zone_column_fails_with_the_reason(self):
        from openpyxl import Workbook
        wb = Workbook()
        wb.active.title = get_domain().sheet_name or "Data"
        wb.active.append(["Nothing", "Useful"])
        path = self.tmp / "bad.xlsx"
        wb.save(path)
        job = jobs.claim("w", job_id=jobs.submit_import(path, "bad.xlsx", importer.Options(), "t").pk)
        job = jobs.run_job(job, heartbeat_interval=None)
        self.assertEqual(job.status, Job.Status.FAILED)
        self.assertIn("zone column", job.error)
        codes = list(job.issues.values_list("code", flat=True))
        self.assertIn("missing_zone_column", codes)
        Job.objects.filter(pk=job.pk).update(status=Job.Status.PENDING, worker="")
        job = jobs.run_job(jobs.claim("w2", job_id=job.pk), heartbeat_interval=None)
        self.assertEqual(list(job.issues.values_list("code", flat=True)), codes, "a rerun replaces its issues")
