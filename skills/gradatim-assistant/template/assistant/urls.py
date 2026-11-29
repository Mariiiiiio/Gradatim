from django.urls import path

from assistant import views
from gradatim.modules import ASSISTANT_EXTERNAL

MOUNT = "api/assistant/"

urlpatterns = [path("ask", views.ask, name="assistant_ask")]
if ASSISTANT_EXTERNAL:
    urlpatterns.append(path("directline-token", views.directline_token, name="assistant_directline_token"))
