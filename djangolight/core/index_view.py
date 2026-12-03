from django.http import HttpRequest, HttpResponseRedirect
from django.shortcuts import redirect


def index(request: HttpRequest) -> HttpResponseRedirect:
    """The site root sends visitors to the matches of the web channel (the online sales entry point)."""
    return redirect("web:match_list")
