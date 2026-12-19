"""Sending notifications: always into the inbox, then (if possible) as a phone pop-up.

The inbox row is saved first and on its own, so a failed pop-up never loses it.
Pop-ups need VAPID keys in `.env` (see `python manage.py generate_vapid_keys`);
without them only the inbox is used.
"""
import json
import logging
import threading

from django.conf import settings
from django.db import transaction

from accounts.phone import PhoneValidationError, phone_lookup_variants

from .models import Notification, PushSubscription

log = logging.getLogger(__name__)


def safe_link(link):
    """Only paths on our own site ("/akaunti/"), never another website."""
    link = (link or "").strip()
    if link.startswith("/") and not link.startswith("//") and "\\" not in link:
        return link[:300]
    return ""


def push_enabled():
    return bool(settings.VAPID_PRIVATE_KEY and settings.VAPID_PUBLIC_KEY)


def _send_push(subscriptions, payload):
    """Send one pop-up to each device. Devices that are gone (404/410) are removed."""
    from pywebpush import WebPushException, webpush

    data = json.dumps(payload)
    for sub in subscriptions:
        try:
            webpush(
                subscription_info=sub.as_subscription_info(),
                data=data,
                vapid_private_key=settings.VAPID_PRIVATE_KEY,
                vapid_claims={"sub": settings.VAPID_SUBJECT},
                timeout=10,
                ttl=86400,
            )
        except WebPushException as exc:
            status = getattr(exc.response, "status_code", None)
            if status in (404, 410):
                sub.delete()
            else:
                log.warning("Push failed for subscription %s: %s", sub.pk, exc)
        except Exception:  # network trouble must never break the page
            log.exception("Push failed for subscription %s", sub.pk)


def _push_later(user_ids, payload, background=False):
    """Send after the database commit, so nobody gets a pop-up for a rolled-back change."""
    if not push_enabled():
        return

    def run():
        subs = list(PushSubscription.objects.filter(user_id__in=user_ids))
        if subs:
            _send_push(subs, payload)

    if background:
        # shortcut: in-process thread; move to a task queue if broadcasts reach many thousands of devices.
        transaction.on_commit(lambda: threading.Thread(target=run, daemon=True).start())
    else:
        transaction.on_commit(run)


def notify(user, *, title, body="", link="", push=True):
    """Put a message in one person's inbox, and pop it up on their phones."""
    link = safe_link(link)
    note = Notification.objects.create(user=user, title=title[:120], body=body, link=link)
    if push:
        _push_later([user.pk], {"title": title, "body": body, "url": link or "/arifa/"})
    return note


def notify_admins(*, title, body="", link=""):
    """Notify every account whose phone is in ADMIN_PHONES."""
    from accounts.models import User

    phones = set()
    for phone in settings.ADMIN_PHONES:
        try:
            phones.update(phone_lookup_variants(phone))
        except PhoneValidationError:
            continue
    for admin in User.objects.filter(phone__in=phones, is_active=True):
        notify(admin, title=title, body=body, link=link)


def broadcast(users, *, title, body="", link=""):
    """Send the same message to many readers. Returns how many inboxes got it."""
    link = safe_link(link)
    user_ids = list(users.values_list("pk", flat=True))
    Notification.objects.bulk_create(
        [Notification(user_id=uid, title=title[:120], body=body, link=link) for uid in user_ids],
        batch_size=500,
    )
    _push_later(user_ids, {"title": title, "body": body, "url": link or "/arifa/"},
                background=True)
    return len(user_ids)
