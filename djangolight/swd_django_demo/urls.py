"""swd_django_demo URL Configuration

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/4.1/topics/http/urls/
"""

from django.contrib import admin
from django.contrib.staticfiles.urls import staticfiles_urlpatterns
from django.urls import include, path

# Map URLs to views
urlpatterns = [
    # the site root and the health probe live in the "core" application
    path("", include("core.urls")),
    path("accounts/", include("customers.urls")),
    # the same sales views, one entry point per Sales Channel: the channel is fixed by the URL, never by a form field
    path("shop/", include(("ticketing.urls", "ticketing"), namespace="web"), {"channel": "WEB"}),
    path("app/", include(("ticketing.urls", "ticketing"), namespace="app"), {"channel": "APP"}),
    path("kiosk/", include(("ticketing.urls", "ticketing"), namespace="kiosk"), {"channel": "KIOSK"}),
    path("box-office/", include(("ticketing.urls", "ticketing"), namespace="box_office"),
         {"channel": "BOX_OFFICE"}),
    # turnstile: the JSON endpoint and the HTML simulator
    path("", include("access.urls")),
    # Map the "admin/" URL to the Django admin site
    path("admin/", admin.site.urls),
]

# Serve static files in development
urlpatterns += staticfiles_urlpatterns()
