"""Addresses for register, login, logout and the reader account page.
"""
from django.urls import path

from .views import admin_password_view, dashboard_view, login_view, logout_view, register_view

urlpatterns = [
    path("register/", register_view, name="register"),
    path("login/", login_view, name="login"),
    path("login/nenosiri/", admin_password_view, name="admin_password"),
    path("logout/", logout_view, name="logout"),
    path("akaunti/", dashboard_view, name="account_dashboard"),
]
