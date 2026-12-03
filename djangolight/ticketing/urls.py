from django.urls import path

from ticketing import views

# mounted once per Sales Channel in swd_django_demo/urls.py; the channel arrives as the `channel` keyword
app_name = "ticketing"

urlpatterns = [
    path("", views.match_list, name="match_list"),
    path("seasons/", views.competition_list, name="competition_list"),
    path("matches/<int:match_id>/", views.select_match_seats, name="select_match"),
    path("seasons/<int:competition_id>/", views.select_season_seats, name="select_season"),
    path("checkout/", views.checkout, name="checkout"),
    path("purchases/<int:purchase_id>/", views.purchase_detail, name="purchase"),
    path("holds/<int:ticket_id>/cancel/", views.cancel_ticket, name="cancel"),
    path("my-tickets/", views.my_tickets, name="my_tickets"),
    path("find/", views.find_ticket, name="find_ticket"),
    path("statistics/", views.statistics, name="statistics"),
    path("matches/", views.match_manage, name="match_manage"),
    path("matches/new/", views.match_edit, name="match_new"),
    path("matches/<int:match_id>/edit/", views.match_edit, name="match_edit"),
]
