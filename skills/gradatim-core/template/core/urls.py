from django.contrib.auth import views as auth_views
from django.urls import path

from core import api, views

urlpatterns = [
    path("login/", auth_views.LoginView.as_view(redirect_authenticated_user=True), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("healthz", views.healthz),
    path("", views.dashboard, name="dashboard"),
    path("search/", views.search, name="search"),
    path("tree/", views.tree, name="tree"),
    path("tree/children/", views.tree_children, name="tree_children"),
    path("node/new/", views.node_new, name="node_new"),
    path("node/<str:node_id>/", views.node_detail, name="node_detail"),
    path("node/<str:node_id>/attrs/", views.node_attrs, name="node_attrs"),
    path("node/<str:node_id>/status/", views.node_status, name="node_status"),
    path("node/<str:node_id>/link/", views.node_link, name="node_link"),
    path("node/<str:node_id>/unlink/", views.node_unlink, name="node_unlink"),
    path("node/<str:node_id>/replace/preview/", views.replace_preview, name="replace_preview"),
    path("node/<str:node_id>/replace/", views.node_replace, name="node_replace"),
    path("node/<str:node_id>/remove/preview/", views.remove_preview, name="remove_preview"),
    path("node/<str:node_id>/remove/", views.node_remove, name="node_remove"),
    path("changes/", views.changes, name="changes"),
    path("changes/<str:group_key>/restore/", views.changes_restore, name="changes_restore"),
    path("api/graph/node/<str:node_id>/", api.node, name="api_node"),
    path("api/graph/ancestors/<str:node_id>/", api.ancestors, name="api_ancestors"),
    path("api/graph/descendants/<str:node_id>/", api.descendants, name="api_descendants"),
    path("api/graph/upstream-paths/<str:node_id>/", api.upstream_paths, name="api_upstream_paths"),
    path("api/graph/common-upstream/", api.common_upstream, name="api_common_upstream"),
    path("api/graph/roots/", api.roots, name="api_roots"),
    path("api/graph/search/", api.search, name="api_search"),
]
