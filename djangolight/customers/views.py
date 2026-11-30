from django.contrib.auth import login
from django.conf import settings
from django.shortcuts import redirect, render

from customers.forms import SignupForm


def signup(request):
    if request.method == "POST":
        form = SignupForm(request.POST)
        if form.is_valid():
            customer = form.save()
            login(request, customer)
            return redirect(settings.LOGIN_REDIRECT_URL)
    else:
        form = SignupForm()
    return render(request, "customers/signup.html", {"form": form})
