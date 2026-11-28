import csv
import os
import uuid
from itertools import chain
from pathlib import Path

from django.conf import settings
from django.http import FileResponse, Http404, StreamingHttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST

from core.auth import is_htmx, require_role
from core.registry import get_domain
from core.services import AUDIT_MODES
from ingest import jobs
from ingest.importer import Options
from ingest.models import Job

MAX_UPLOAD_BYTES = int(os.environ.get("GRADATIM_MAX_UPLOAD_MB", "25")) * 1024 * 1024
RECENT_JOBS = 50
SHOWN_ISSUES = 200
HEALTH_KEYS = ("cycles", "orphans", "hierarchy_violations", "unknown_categories")


def _start(job: Job) -> None:
    if settings.DEBUG and os.environ.get("GRADATIM_INGEST_INLINE", "1") != "0":
        jobs.run_inline(job)


def _home(request, errors=(), status=200):
    qs = Job.objects.all()
    total = qs.count()
    return render(request, "ingest/home.html", {
        "jobs": qs[:RECENT_JOBS], "jobs_total": total, "jobs_truncated": total > RECENT_JOBS,
        "errors": errors, "audit_modes": AUDIT_MODES, "domain": get_domain(),
    }, status=status)


@require_GET
@require_role("editor")
def home(request):
    return _home(request)


def parse_options(post) -> Options:
    zone = post.get("zone", "").strip() or None
    return Options(mode="replace_zone" if post.get("replace_zone") else "append", zone=zone,
                   dry_run=bool(post.get("dry_run")), audit=post.get("audit", "summary"))


@require_POST
@require_role("editor")
def upload(request):
    f = request.FILES.get("file")
    errors = []
    if f is None:
        errors.append("Choose an .xlsx file.")
    elif not f.name.lower().endswith(".xlsx"):
        errors.append(f"{f.name} is not an .xlsx workbook.")
    elif f.size > MAX_UPLOAD_BYTES:
        errors.append(f"{f.name} is larger than {MAX_UPLOAD_BYTES // (1024 * 1024)} MB.")
    try:
        options = parse_options(request.POST)
    except ValueError as e:
        errors.append(str(e))
    if errors:
        return _home(request, errors, status=400)
    path = jobs.job_dir() / f"upload-{uuid.uuid4().hex}.xlsx"
    with open(path, "wb") as out:
        for part in f.chunks():
            out.write(part)
    job = jobs.submit_import(path, Path(f.name).name, options, request.user.get_username())
    _start(job)
    return redirect("ingest_job", job_id=job.pk)


@require_POST
@require_role("editor")
def export_start(request):
    job = jobs.submit_export(request.user.get_username())
    _start(job)
    return redirect("ingest_job", job_id=job.pk)


def _job_context(job: Job) -> dict:
    issues = job.issues.all()
    total = issues.count()
    before, after = job.health_before or {}, job.health_after or {}
    health = [(k, before.get(k), after.get(k)) for k in HEALTH_KEYS] if before else []
    return {"job": job, "issues": issues[:SHOWN_ISSUES], "issues_total": total,
            "issues_truncated": total > SHOWN_ISSUES, "health": health}


@require_GET
@require_role("editor")
def job_detail(request, job_id):
    return render(request, "ingest/job.html", _job_context(get_object_or_404(Job, pk=job_id)))


@require_GET
@require_role("editor")
def job_status(request, job_id):
    return render(request, "ingest/_job.html", _job_context(get_object_or_404(Job, pk=job_id)))


@require_POST
@require_role("editor")
def job_cancel(request, job_id):
    job = jobs.request_cancel(get_object_or_404(Job, pk=job_id))
    if is_htmx(request):
        return render(request, "ingest/_job.html", _job_context(job))
    return redirect("ingest_job", job_id=job.pk)


class _Echo:
    def write(self, value):
        return value


@require_GET
@require_role("editor")
def job_issues_csv(request, job_id):
    job = get_object_or_404(Job, pk=job_id)
    writer = csv.writer(_Echo())
    rows = ([i.row or "", i.column, i.severity, i.code, i.message] for i in job.issues.iterator())
    body = (writer.writerow(r) for r in chain([["row", "column", "severity", "code", "message"]], rows))
    resp = StreamingHttpResponse(body, content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="issues-{job.pk}.csv"'
    return resp


@require_GET
@require_role("editor")
def job_download(request, job_id):
    job = get_object_or_404(Job, pk=job_id, kind=Job.Kind.EXPORT, status=Job.Status.DONE)
    path = Path(job.output_path)
    if not path.is_file() or path.resolve().parent != jobs.job_dir().resolve():
        raise Http404("the export file is gone")
    name = f"{get_domain().name}-{job.finished_at:%Y%m%d-%H%M%S}.xlsx"
    return FileResponse(open(path, "rb"), as_attachment=True, filename=name)

