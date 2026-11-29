from django.urls import path

from ingest import views

urlpatterns = [
    path("", views.home, name="ingest_home"),
    path("upload/", views.upload, name="ingest_upload"),
    path("export/", views.export_start, name="ingest_export"),
    path("jobs/<uuid:job_id>/", views.job_detail, name="ingest_job"),
    path("jobs/<uuid:job_id>/status/", views.job_status, name="ingest_job_status"),
    path("jobs/<uuid:job_id>/cancel/", views.job_cancel, name="ingest_job_cancel"),
    path("jobs/<uuid:job_id>/issues.csv", views.job_issues_csv, name="ingest_job_issues_csv"),
    path("jobs/<uuid:job_id>/download/", views.job_download, name="ingest_job_download"),
]
