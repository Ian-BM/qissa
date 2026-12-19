"""Credits: the price, buying, approving, spending and the ledger check.

1 credit = 1 book = CREDIT_PRICE_TZS. This file is the ONLY place that changes a
reader's `credit_balance`, and every change writes a CreditTransaction row in the
same database transaction, so the balance always equals the sum of the ledger.
"""
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.urls import reverse
from django.utils import timezone

from .models import CreditRequest, CreditTransaction, User

CREDIT_PRICE_TZS = 1000
MAX_PENDING_REQUESTS = 3
MAX_CREDITS_PER_REQUEST = 100
PAYMENT_NUMBER = "0621932919"  # M-Pesa number readers pay to


class CreditError(ValueError):
    """A credit action that cannot happen; the message is shown to the person."""


def _change_balance(user_id, amount, **ledger):
    """Add `amount` (may be negative) to a balance and write the ledger row.

    Must run inside transaction.atomic(). Locks the reader's row first, so two
    requests at the same time cannot both spend the same credit.
    """
    user = User.objects.select_for_update().get(pk=user_id)
    if user.credit_balance + amount < 0:
        raise CreditError("Salio halitoshi.")
    user.credit_balance += amount
    user.save(update_fields=["credit_balance"])
    CreditTransaction.objects.create(user=user, amount=amount, **ledger)
    return user


def create_request(user, *, credits, reference):
    """A reader says "I paid for `credits` credits"; it waits for the admin."""
    reference = (reference or "").strip()
    if not 1 <= credits <= MAX_CREDITS_PER_REQUEST:
        raise CreditError(f"Chagua credits kati ya 1 na {MAX_CREDITS_PER_REQUEST}.")
    if not reference or len(reference) > 100:
        raise CreditError("Weka jina la aliyetuma au kumbukumbu ya muamala wa M-Pesa.")

    with transaction.atomic():
        # Lock the reader so two quick submits cannot both pass the pending limit.
        User.objects.select_for_update().get(pk=user.pk)
        pending = CreditRequest.objects.filter(user=user, status=CreditRequest.PENDING).count()
        if pending >= MAX_PENDING_REQUESTS:
            raise CreditError(
                f"Una maombi {pending} yanayosubiri. Subiri yathibitishwe kwanza."
            )
        request = CreditRequest.objects.create(
            user=user,
            credits=credits,
            amount_tzs=credits * CREDIT_PRICE_TZS,
            reference=reference,
            phone=user.phone,
        )

    from notifications.services import notify_admins

    notify_admins(
        title="Ombi jipya la credits",
        body=f"{user.phone} ameomba credits {credits} (TZS {credits * CREDIT_PRICE_TZS:,}). Kumbukumbu: {reference}",
        link="/dashboard/credits/?status=PENDING",
    )
    return request


def approve_request(request_id, *, credits, admin):
    """Give the reader `credits` (the admin may change the number) exactly once.

    Returns (request, granted_now). A second call for the same request (double
    click, refresh) changes nothing and returns granted_now=False.
    """
    if credits < 1 or credits > MAX_CREDITS_PER_REQUEST:
        raise CreditError(f"Credits ziwe kati ya 1 na {MAX_CREDITS_PER_REQUEST}.")

    with transaction.atomic():
        req = CreditRequest.objects.select_for_update().get(pk=request_id)
        if req.status != CreditRequest.PENDING:
            return req, False
        user = _change_balance(
            req.user_id, credits,
            reason=CreditTransaction.PURCHASE_APPROVED, request=req, created_by=admin,
        )
        req.status = CreditRequest.APPROVED
        req.credits_granted = credits
        req.decided_by = admin
        req.decided_at = timezone.now()
        req.save(update_fields=["status", "credits_granted", "decided_by", "decided_at"])

    from notifications.services import notify

    notify(
        user,
        title="Credits zimeongezwa",
        body=f"Credits {credits} zimeongezwa. Salio lako: {user.credit_balance}",
        link="/akaunti/",
    )
    return req, True


def reject_request(request_id, *, admin, reason=""):
    """Turn a pending request down. Returns (request, rejected_now)."""
    reason = (reason or "").strip()[:200]
    with transaction.atomic():
        req = CreditRequest.objects.select_for_update().select_related("user").get(pk=request_id)
        if req.status != CreditRequest.PENDING:
            return req, False
        req.status = CreditRequest.REJECTED
        req.reject_reason = reason
        req.decided_by = admin
        req.decided_at = timezone.now()
        req.save(update_fields=["status", "reject_reason", "decided_by", "decided_at"])

    from notifications.services import notify

    notify(
        req.user,
        title="Ombi la credits limekataliwa",
        body=f"Ombi lako la credits {req.credits} limekataliwa."
        + (f" Sababu: {reason}" if reason else ""),
        link="/akaunti/",
    )
    return req, True


def admin_adjust(user, *, amount, admin):
    """The admin gives (or, with a minus number, takes back) credits by hand."""
    if amount == 0:
        raise CreditError("Weka idadi ya credits isiyo sifuri.")
    with transaction.atomic():
        user = _change_balance(
            user.pk, amount, reason=CreditTransaction.ADMIN_ADJUST, created_by=admin
        )
    if amount > 0:
        from notifications.services import notify

        notify(
            user,
            title="Credits zimeongezwa",
            body=f"Credits {amount} zimeongezwa. Salio lako: {user.credit_balance}",
            link="/akaunti/",
        )
    return user


def unlock_story(user, story):
    """Spend 1 credit to own the whole book. Never charges twice for one story.

    Returns True when this call unlocked it, False when the reader already had it.
    """
    from stories.models import StoryAccess, StoryUnlock

    with transaction.atomic():
        # Lock the reader first: a second click waits here, then sees the unlock.
        locked_user = User.objects.select_for_update().get(pk=user.pk)
        if StoryUnlock.objects.filter(user=locked_user, story=story).exists():
            return False
        if locked_user.credit_balance < 1:
            raise CreditError("Huna credits. Nunua credits ili kufungua kitabu hiki.")
        try:
            with transaction.atomic():
                StoryUnlock.objects.create(user=locked_user, story=story)
        except IntegrityError:  # the unique (user, story) rule caught a duplicate
            return False
        _change_balance(
            locked_user.pk, -1, reason=CreditTransaction.STORY_UNLOCK, story=story
        )
        # StoryAccess carries the "view counted" marker used by reader_stats.
        StoryAccess.objects.get_or_create(user=locked_user, story=story)

    from notifications.services import notify

    notify(
        user,
        title="Kitabu kimefunguliwa",
        body=f"Umefungua \"{story.title}\". Sura zote ni zako.",
        link=reverse("story_detail", args=[story.slug]),
        push=False,
    )
    return True


def ledger_mismatches():
    """Readers whose balance is not the sum of their ledger. Should always be empty."""
    totals = dict(
        CreditTransaction.objects.values_list("user_id").annotate(total=Sum("amount"))
    )
    wrong = []
    for user_id, balance in User.objects.values_list("id", "credit_balance"):
        if balance != totals.get(user_id, 0):
            wrong.append((user_id, balance, totals.get(user_id, 0)))
    return wrong


def credit_totals():
    """Numbers for the dashboard: pending count, credits granted, TZS received."""
    approved = CreditRequest.objects.filter(status=CreditRequest.APPROVED)
    granted = approved.aggregate(total=Sum("credits_granted"))["total"] or 0
    return {
        "pending": CreditRequest.objects.filter(status=CreditRequest.PENDING).count(),
        "credits_granted": granted,
        "tzs_received": granted * CREDIT_PRICE_TZS,
        "tzs_received_display": f"{granted * CREDIT_PRICE_TZS:,}",
    }
