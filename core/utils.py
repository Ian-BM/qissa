"""Small helpers shared by every app: admin access and reader-stat rules."""
from functools import wraps

from django.conf import settings
from django.http import HttpResponseForbidden
from django.shortcuts import redirect
from django.urls import reverse

from accounts.phone import PhoneValidationError, phone_lookup_variants


# ---------------------------------------------------------------------------
# Dashboard access
# ---------------------------------------------------------------------------
# Set in the session only by the admin password step (accounts.views.admin_password_view).
ADMIN_SESSION_KEY = "admin_password_ok"


def is_admin_account(user) -> bool:
    """Staff, or a phone listed in settings.ADMIN_PHONES (any spelling)."""
    if not getattr(user, "is_authenticated", False):
        return False
    return user.is_staff or user.phone in _all_spellings(settings.ADMIN_PHONES)


def is_admin_phone(phone) -> bool:
    """True when this number belongs to ADMIN_PHONES (any spelling)."""
    try:
        return bool(set(phone_lookup_variants(phone)) & _all_spellings(settings.ADMIN_PHONES))
    except PhoneValidationError:
        return False


def admin_required(view_func):
    """Only let an admin who passed the password step open a view.

    Put `@admin_required` above any dashboard view. A phone-only login is never
    enough, whichever page created the session.
    """

    @wraps(view_func)
    def _wrapped_view(request, *args, **kwargs):
        user = request.user
        if not user.is_authenticated:
            return HttpResponseForbidden("Not authenticated")
        if not is_admin_account(user):
            return HttpResponseForbidden("Admins only")
        if not user.has_usable_password():
            return HttpResponseForbidden(
                "Nenosiri la admin bado halijawekwa. Kwenye server endesha: "
                f"python manage.py set_admin_password {user.phone}"
            )
        if request.session.get(ADMIN_SESSION_KEY) != user.pk:
            return redirect(f"{reverse('login')}?next={request.path}")

        response = view_func(request, *args, **kwargs)

        if response is None:
            return HttpResponseForbidden("Invalid response from view")

        return response

    return _wrapped_view


# ---------------------------------------------------------------------------
# Reader statistics: who should NOT be counted
# ---------------------------------------------------------------------------
def _all_spellings(phones) -> set:
    """Return every way each phone can be written (0754... and +255754...)."""
    spellings = set()
    for phone in phones:
        try:
            spellings.update(phone_lookup_variants(phone))
        except PhoneValidationError:
            spellings.add(phone)  # keep odd values as typed
    return spellings


def is_excluded_reader(user) -> bool:
    """True when this person's reading must not be counted in the statistics.

    Excluded: staff accounts, dashboard admins (ADMIN_PHONES) and the owner's
    numbers in settings.EXCLUDED_READER_PHONES. Visitors who are not logged in
    cannot be recognised, so they are always counted.
    """
    if not getattr(user, "is_authenticated", False):
        return False
    if user.is_staff:
        return True

    excluded = _all_spellings(
        list(settings.EXCLUDED_READER_PHONES) + list(settings.ADMIN_PHONES)
    )
    return user.phone in excluded
