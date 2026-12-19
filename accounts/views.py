"""Reader accounts: register, log in, log out and the reader's own page.

Readers log in with a phone number only. Admin accounts (staff and
ADMIN_PHONES) must also pass a password step before any session is created.
"""
from datetime import timedelta
from urllib.parse import quote

from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_http_methods

from accounts.models import AdminLoginFailure, User
from accounts.phone import PhoneValidationError, phone_lookup_variants, validate_phone
from core.utils import ADMIN_SESSION_KEY, is_admin_account, is_admin_phone
from shorts.models import ShortStory
from stories.models import Story, StoryReaction


# Wrong admin passwords allowed per IP and per number in the window below.
ADMIN_MAX_FAILURES = 5
ADMIN_FAILURE_WINDOW = timedelta(minutes=15)
_PENDING_ADMIN_KEY = "pending_admin_id"


def _client_ip(request):
    """The visitor's IP. Behind nginx, the last X-Forwarded-For entry is the one nginx added."""
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if forwarded:
        return forwarded.split(",")[-1].strip()[:45]
    return request.META.get("REMOTE_ADDR", "")[:45]


def _admin_locked_out(phone, ip):
    since = timezone.now() - ADMIN_FAILURE_WINDOW
    recent = AdminLoginFailure.objects.filter(created_at__gte=since)
    return (
        recent.filter(phone=phone).count() >= ADMIN_MAX_FAILURES
        or recent.filter(ip=ip).count() >= ADMIN_MAX_FAILURES
    )


def _next_url(request):
    """Where to send the reader after login/registration.

    Uses the `?next=` address when it points back into our own site (so a
    reader who was sent to log in while paying returns to the payment), and
    the homepage otherwise.
    """
    next_url = request.GET.get("next", "")
    if next_url and url_has_allowed_host_and_scheme(
        next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return next_url
    return "/"


def _auth_form_context(**extra):


    """Default values for the login / register forms."""
    context = {
        "phone": "",
        "name": "",
    }
    context.update(extra)
    return context


@require_http_methods(["GET", "POST"])
def register_view(request):
    """Create a new reader account from a name and phone number."""
    if request.method == "POST":
        name = request.POST.get("name", "").strip()
        phone_input = request.POST.get("phone", "")

        try:
            phone = validate_phone(phone_input)
        except PhoneValidationError as exc:
            return render(
                request,
                "accounts/register.html",
                _auth_form_context(
                    error=str(exc),
                    name=name,
                    phone=phone_input,
                ),
            )

        if not name:
            return render(
                request,
                "accounts/register.html",
                _auth_form_context(
                    error="All fields are required",
                    name=name,
                    phone=phone_input,
                ),
            )

        if is_admin_phone(phone):
            return render(
                request,
                "accounts/register.html",
                _auth_form_context(
                    error="Namba hii haiwezi kusajiliwa hapa.",
                    name=name,
                    phone=phone_input,
                ),
            )

        if User.objects.filter(phone__in=phone_lookup_variants(phone)).exists():
            return render(
                request,
                "accounts/register.html",
                _auth_form_context(
                    error="Phone number already registered",
                    name=name,
                    phone=phone_input,
                ),
            )

        user = User.objects.create_user(phone=phone, name=name)
        login(request, user)
        return redirect(_next_url(request))

    return render(request, "accounts/register.html", _auth_form_context())


@require_http_methods(["GET", "POST"])
def login_view(request):
    """Log a reader in by phone number."""
    if request.method == "POST":
        phone_input = request.POST.get("phone", "")

        try:
            phone_variants = phone_lookup_variants(phone_input)
        except PhoneValidationError as exc:
            return render(
                request,
                "accounts/login.html",
                _auth_form_context(
                    error=str(exc),
                    phone=phone_input,
                ),
            )

        user = User.objects.filter(phone__in=phone_variants).first()

        if not user:
            return render(
                request,
                "accounts/login.html",
                _auth_form_context(
                    error="Phone number not registered",
                    phone=phone_input,
                ),
            )

        if is_admin_account(user):
            # Admins never get a session from the phone alone.
            if not user.has_usable_password():
                return render(
                    request,
                    "accounts/login.html",
                    _auth_form_context(
                        error=(
                            "Namba hii ni ya admin na bado haina nenosiri. Kwenye server endesha: "
                            f"python manage.py set_admin_password {user.phone}"
                        ),
                        phone=phone_input,
                    ),
                )
            request.session[_PENDING_ADMIN_KEY] = user.pk
            return redirect(f"{reverse('admin_password')}?next={quote(_next_url(request))}")

        login(request, user)
        return redirect(_next_url(request))

    return render(request, "accounts/login.html", _auth_form_context())


@require_http_methods(["GET", "POST"])
def admin_password_view(request):
    """Second login step for admin numbers: the password set with set_admin_password."""
    user = User.objects.filter(pk=request.session.get(_PENDING_ADMIN_KEY)).first()
    if not user or not is_admin_account(user) or not user.has_usable_password():
        return redirect("login")

    context = {"phone": user.phone}
    if request.method == "POST":
        ip = _client_ip(request)
        if _admin_locked_out(user.phone, ip):
            context["error"] = "Majaribio mengi yasiyo sahihi. Subiri dakika 15 kisha ujaribu tena."
            return render(request, "accounts/admin_password.html", context, status=429)
        if not user.check_password(request.POST.get("password", "")):
            AdminLoginFailure.objects.create(phone=user.phone, ip=ip)
            context["error"] = "Nenosiri si sahihi."
            return render(request, "accounts/admin_password.html", context)

        login(request, user)  # new session key; the pending marker goes with the old one
        request.session[ADMIN_SESSION_KEY] = user.pk
        return redirect(_next_url(request))

    return render(request, "accounts/admin_password.html", context)


@login_required
def logout_view(request):
    """Log the reader out."""
    logout(request)
    return redirect("/login/")


@login_required
def dashboard_view(request):
    """The reader's own account page (/akaunti/): credits, requests and stories."""
    user = request.user
    recent_cutoff = timezone.now() - timedelta(days=7)

    liked_story_ids = StoryReaction.objects.filter(
        user=user, value=StoryReaction.LIKE
    ).values_list("story_id", flat=True)
    liked_stories = Story.objects.filter(id__in=liked_story_ids, is_published=True)

    liked_shorts = ShortStory.objects.filter(
        story_likes__user=user, published=True
    ).distinct()

    recent_stories = Story.objects.filter(
        is_published=True, created_at__gte=recent_cutoff
    ).order_by("-created_at")[:6]

    unlocked_stories = Story.objects.filter(unlocks__user=user).order_by("-unlocks__created_at")

    return render(
        request,
        "accounts/dashboard.html",
        {
            "liked_stories": liked_stories,
            "liked_shorts": liked_shorts,
            "recent_stories": recent_stories,
            "credit_requests": user.credit_requests.all()[:10],
            "unlocked_stories": unlocked_stories,
        },
    )
