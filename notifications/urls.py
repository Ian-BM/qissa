from django.urls import path

from . import views

urlpatterns = [
    path("arifa/", views.inbox, name="notifications_inbox"),
    path("arifa/soma-zote/", views.mark_all_read, name="notifications_mark_all_read"),
    path("arifa/push/", views.subscribe, name="notifications_subscribe"),
    path("arifa/<int:note_id>/", views.open_note, name="notifications_open"),
    path("sw.js", views.service_worker, name="service_worker"),
]
