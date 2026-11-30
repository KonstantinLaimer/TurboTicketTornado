from django.urls import path

from access import views

app_name = "access"

urlpatterns = [
    path("api/access/check", views.EntryCheckView.as_view(), name="entry_check"),
    path("access/", views.simulator, name="simulator"),
]
