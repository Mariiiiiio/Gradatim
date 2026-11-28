"""The ingest pages over HTTP: roles, upload, polling, cancel, issues CSV and export download."""
import json
import os
import shutil
import tempfile
from pathlib import Path
from unittest import mock

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase

from core.models import Node, Profile
from ingest import jobs
from ingest.models import Job
from verify.test_oracle_core import run_synth

HX = {"HTTP_HX_REQUEST": "true"}


class IngestHttpTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.data = Path(tempfile.mkdtemp(prefix="gradatim-http-"))
        cls.addClassCleanup(shutil.rmtree, cls.data, True)
        cls.expected = run_synth(cls.data, "--seed", "3", "--zones", "2", "--rows", "20", "--messy")
        cls.viewer = User.objects.create_user("viewer", password="pw-viewer-1")
        cls.editor = User.objects.create_user("editor", password="pw-editor-1")
        Profile.objects.create(user=cls.viewer, role="viewer")
        Profile.objects.create(user=cls.editor, role="editor")

    def setUp(self):
        env = mock.patch.dict(os.environ, {"GRADATIM_INGEST_DIR": str(self.data / "jobs")})
        env.start()
        self.addCleanup(env.stop)

    def run_queued(self):
        with self.captureOnCommitCallbacks(execute=True):
            while (job := jobs.claim("test")) is not None:
                jobs.run_job(job, heartbeat_interval=None)

    def upload(self, **fields):
        content = (self.data / "dataset.xlsx").read_bytes()
        return self.client.post("/ingest/upload/", {"file": SimpleUploadedFile("dataset.xlsx", content), **fields})

    def test_viewers_are_refused_and_htmx_gets_a_toast(self):
        self.client.force_login(self.viewer)
        self.assertEqual(self.client.get("/ingest/").status_code, 403)
        r = self.client.post("/ingest/export/", **HX)
        self.assertEqual(r.status_code, 403)
        self.assertIn("editor", json.loads(r["HX-Trigger"])["toast"]["message"])
        self.assertFalse(Job.objects.exists())
        self.assertNotContains(self.client.get("/"), "/ingest/")

    def test_editor_sees_the_nav_link(self):
        self.client.force_login(self.editor)
        self.assertContains(self.client.get("/"), 'href="/ingest/"')

    def test_upload_runs_and_the_job_page_shows_counts_and_issues(self):
        self.client.force_login(self.editor)
        r = self.upload()
        job = Job.objects.get()
        self.assertRedirects(r, f"/ingest/jobs/{job.pk}/", fetch_redirect_response=False)
        pending = self.client.get(f"/ingest/jobs/{job.pk}/status/", **HX)
        self.assertContains(pending, 'hx-trigger="every 1s"')
        self.run_queued()
        job.refresh_from_db()
        self.assertEqual(job.status, Job.Status.DONE, job.error)
        self.assertEqual(Node.objects.count(), len(self.expected["nodes"]))
        page = self.client.get(f"/ingest/jobs/{job.pk}/")
        self.assertContains(page, "created_nodes")
        self.assertContains(page, "summary_row")
        self.assertNotContains(self.client.get(f"/ingest/jobs/{job.pk}/status/", **HX), "hx-trigger")
        csv = b"".join(self.client.get(f"/ingest/jobs/{job.pk}/issues.csv").streaming_content).decode()
        self.assertTrue(csv.startswith("row,column,severity,code,message"))
        self.assertIn("summary_row", csv)

    def test_dry_run_upload_writes_nothing(self):
        self.client.force_login(self.editor)
        self.upload(dry_run="1")
        self.run_queued()
        job = Job.objects.get()
        self.assertEqual((job.status, job.counts["rows_rejected"]), (Job.Status.DONE, 0))
        self.assertEqual(Node.objects.count(), 0)

    def test_bad_uploads_are_refused_with_a_reason(self):
        self.client.force_login(self.editor)
        r = self.client.post("/ingest/upload/", {"file": SimpleUploadedFile("notes.txt", b"hello")})
        self.assertContains(r, "is not an .xlsx workbook", status_code=400)
        r = self.upload(replace_zone="1")
        self.assertContains(r, "replace_zone needs a zone", status_code=400)
        self.assertFalse(Job.objects.exists())

    def test_cancel_a_queued_job_over_htmx(self):
        self.client.force_login(self.editor)
        self.client.post("/ingest/export/")
        job = Job.objects.get()
        r = self.client.post(f"/ingest/jobs/{job.pk}/cancel/", **HX)
        self.assertContains(r, "cancelled")
        job.refresh_from_db()
        self.assertEqual(job.status, Job.Status.CANCELLED)

    def test_export_download(self):
        self.client.force_login(self.editor)
        self.upload()
        self.run_queued()
        self.client.post("/ingest/export/")
        self.run_queued()
        job = Job.objects.get(kind=Job.Kind.EXPORT)
        self.assertTrue(job.counts["lossless"], job.counts)
        r = self.client.get(f"/ingest/jobs/{job.pk}/download/")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(b"".join(r.streaming_content).startswith(b"PK"))
        self.assertIn("attachment", r["Content-Disposition"])
