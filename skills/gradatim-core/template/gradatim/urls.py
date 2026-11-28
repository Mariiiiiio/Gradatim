from importlib import import_module
from importlib.util import find_spec

from django.contrib import admin
from django.urls import include, path

from gradatim.modules import MODULES

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("core.urls")),
]
urlpatterns += [path(getattr(import_module(f"{m}.urls"), "MOUNT", f"{m}/"), include(f"{m}.urls"))
                for m in MODULES if m != "core" and find_spec(f"{m}.urls")]
