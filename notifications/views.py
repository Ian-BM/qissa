"""Inbox pages and the Web Push endpoints.

  inbox          /arifa/                     the reader's notifications
  open_note      /arifa/<id>/                mark one read, then go to its link
  mark_all_read  /arifa/soma-zote/           POST: mark everything read
  subscribe      /arifa/push/                POST: save this device for pop-ups
  service_worker /sw.js                      the service worker (must sit at the site root)
"""
import json

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import HttpResponse, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from .models import Notification, PushSubscription
from .services import push_enabled


@login_required
@require_http_methods(["GET"])
def inbox(request):
    notes = Paginator(request.user.notifications.all(), 30).get_page(request.GET.get("page"))
    return render(
        request,
        "notifications/inbox.html",
        {
            "notes": notes,
            "push_enabled": push_enabled(),
            "vapid_public_key": settings.VAPID_PUBLIC_KEY,
        },
    )


@login_required
@require_http_methods(["GET"])
def open_note(request, note_id):
    note = get_object_or_404(Notification, id=note_id, user=request.user)
    if not note.read_at:
        note.read_at = timezone.now()
        note.save(update_fields=["read_at"])
    return redirect(note.link or "notifications_inbox")


@login_required
@require_POST
def mark_all_read(request):
    request.user.notifications.filter(read_at__isnull=True).update(read_at=timezone.now())
    return redirect("notifications_inbox")


@login_required
@require_POST
def subscribe(request):
    """Body: the browser's PushSubscription JSON ({endpoint, keys: {p256dh, auth}})."""
    try:
        data = json.loads(request.body)
        endpoint = data["endpoint"]
        p256dh = data["keys"]["p256dh"]
        auth = data["keys"]["auth"]
    except (ValueError, KeyError, TypeError):
        return HttpResponseBadRequest("invalid subscription")
    if not (isinstance(endpoint, str) and endpoint.startswith("https://") and len(endpoint) <= 500
            and isinstance(p256dh, str) and len(p256dh) <= 200
            and isinstance(auth, str) and len(auth) <= 100):
        return HttpResponseBadRequest("invalid subscription")
    # One row per device; if another account used this browser before, it moves to this one.
    PushSubscription.objects.update_or_create(
        endpoint=endpoint, defaults={"user": request.user, "p256dh": p256dh, "auth": auth}
    )
    return JsonResponse({"ok": True})


@never_cache
def service_worker(request):
    path = settings.BASE_DIR / "static" / "js" / "sw.js"
    return HttpResponse(path.read_text(), content_type="application/javascript")
