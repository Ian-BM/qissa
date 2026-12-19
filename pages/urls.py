"""Addresses for the homepage, long-story list and Nunua Credits page.
"""
from django.urls import path

from django.views.generic import RedirectView

from .views import buy_credits, home, stories_list

urlpatterns = [
    path("", home, name="home"),
    path("simulizi-ndefu/", stories_list, name="stories_list"),
    path("nunua-credits/", buy_credits, name="buy_credits"),
    # Old Premium address: old links and bookmarks land on the credits page.
    path("premium/", RedirectView.as_view(pattern_name="buy_credits"), name="premium"),
]
