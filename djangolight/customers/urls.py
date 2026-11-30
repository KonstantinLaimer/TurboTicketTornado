from django.contrib.auth.views import LoginView
from django.urls import path

from customers import views

app_name = "customers"

urlpatterns = [
    path("login/", LoginView.as_view(template_name="customers/login.html"), name="login"),
    path("signup/", views.signup, name="signup"),
]
