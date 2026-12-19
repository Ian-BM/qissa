"""Database tables for people.

  User               a reader account (phone number is the login), credit balance, Premium dates
  PremiumActivation  record of each paid Premium period (old plans, grandfathered)
  CreditRequest      a reader says "I paid for N credits"; the admin approves or rejects
  CreditTransaction  the credit ledger: every + and - to a balance
  AdminLoginFailure  wrong admin passwords, for the rate limit
  Author             pen-name profile attached to a user
  AuthorApplication  a request to become an author
"""
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.contrib.auth.models import (
    AbstractBaseUser, BaseUserManager, PermissionsMixin
)
from django.utils.text import slugify

from .phone import PhoneValidationError, validate_phone
class UserManager(BaseUserManager):
    def create_user(self, phone, name=None):
        """Create a reader account for a valid phone number (no password)."""
        if not phone:
            raise ValueError("Phone number is required")
        
        try:
            normalized_phone = validate_phone(phone)
        except PhoneValidationError as exc:
            raise ValueError(str(exc)) from exc

        user = self.model(
        phone=normalized_phone,
            name=name or ""
        )
        user.set_unusable_password()
        user.save(using=self._db)
        return user

    def create_superuser(self, phone, name, password=None):
        """Create a staff account with a password for /admin/."""
        user = self.create_user(phone, name)
        user.is_staff = True
        user.is_superuser = True
        user.set_password(password)
        user.save()
        return user


class User(AbstractBaseUser, PermissionsMixin):
    phone = models.CharField(max_length=16, unique=True)
    name = models.CharField(max_length=100)

    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)

    # Never change directly: use accounts/credits.py, which also writes the ledger.
    credit_balance = models.PositiveIntegerField(default=0)

    is_premium = models.BooleanField(default=False)
    premium_start = models.DateField(null=True, blank=True)
    premium_end = models.DateField(null=True, blank=True)
    premium_activated_at = models.DateTimeField(null=True, blank=True)
    premium_expires_at = models.DateTimeField(null=True, blank=True)
    last_read_story = models.ForeignKey(
        "stories.Story",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    last_read_chapter = models.ForeignKey(
        "stories.Chapter",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )

    objects = UserManager()

    def clean(self):
        super().clean()
        try:
            self.phone = validate_phone(self.phone)
        except PhoneValidationError as exc:
            raise ValidationError({"phone": str(exc)}) from exc


    USERNAME_FIELD = "phone"
    REQUIRED_FIELDS = ["name"]

    def __str__(self):
        return self.phone

    def subscription_expires_at(self):
        """Keep legacy date subscriptions valid through their entire end date."""
        from datetime import datetime, time, timedelta
        from django.utils import timezone

        if self.premium_expires_at:
            return self.premium_expires_at
        if self.premium_end:
            return timezone.make_aware(
                datetime.combine(self.premium_end + timedelta(days=1), time.min),
                timezone.get_default_timezone(),
            )
        return None

    def is_subscription_active(self):
        """True while the reader's Premium has not yet run out."""
        from django.utils import timezone

        expiry = self.subscription_expires_at()
        return bool(self.is_premium and expiry and timezone.now() < expiry)


class PremiumActivation(models.Model):
    """One row per Premium period that was paid for (the audit trail).

    A payment reference can only be used once, so the same payment can never
    give Premium twice. verified_by is the staff member who checked it.
    """
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                             related_name="premium_activations")
    plan = models.CharField(max_length=10, choices=[
        ("daily", "Kila Siku"), ("weekly", "Kila Wiki"), ("monthly", "Kila Mwezi")])
    amount = models.PositiveIntegerField()
    payment_reference = models.CharField(max_length=100, unique=True)
    activated_at = models.DateTimeField()
    expires_at = models.DateTimeField()
    verified_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                   related_name="verified_premium_activations")

    class Meta:
        ordering = ["-activated_at"]


class CreditRequest(models.Model):
    """A reader paid by M-Pesa and asks for credits. The admin checks and decides."""

    PENDING, APPROVED, REJECTED = "PENDING", "APPROVED", "REJECTED"
    STATUS_CHOICES = [
        (PENDING, "Inasubiri"),
        (APPROVED, "Imekubaliwa"),
        (REJECTED, "Imekataliwa"),
    ]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                             related_name="credit_requests")
    credits = models.PositiveIntegerField()           # what the reader asked for
    amount_tzs = models.PositiveIntegerField()        # credits x price, set by the server
    reference = models.CharField(max_length=100)      # sender name or M-Pesa reference
    phone = models.CharField(max_length=16)           # the reader's login number
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=PENDING)
    credits_granted = models.PositiveIntegerField(null=True, blank=True)
    reject_reason = models.CharField(max_length=200, blank=True)
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                   null=True, blank=True, related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.phone}: {self.credits} credits ({self.status})"

    @property
    def amount_display(self):
        """Amount with a thousands comma, e.g. 5,000."""
        return f"{self.amount_tzs:,}"


class CreditTransaction(models.Model):
    """One row per change to a balance. The balance always equals the sum of `amount`."""

    PURCHASE_APPROVED = "PURCHASE_APPROVED"
    STORY_UNLOCK = "STORY_UNLOCK"
    ADMIN_ADJUST = "ADMIN_ADJUST"
    REASON_CHOICES = [
        (PURCHASE_APPROVED, "Ununuzi umekubaliwa"),
        (STORY_UNLOCK, "Kitabu kimefunguliwa"),
        (ADMIN_ADJUST, "Marekebisho ya admin"),
    ]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                             related_name="credit_transactions")
    amount = models.IntegerField()  # + added, - spent
    reason = models.CharField(max_length=20, choices=REASON_CHOICES)
    request = models.OneToOneField(CreditRequest, on_delete=models.PROTECT,
                                   null=True, blank=True, related_name="transaction")
    story = models.ForeignKey("stories.Story", on_delete=models.SET_NULL,
                              null=True, blank=True, related_name="+")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                   null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class AdminLoginFailure(models.Model):
    """A wrong password on the admin login step (counted for the rate limit)."""

    phone = models.CharField(max_length=16, db_index=True)
    ip = models.CharField(max_length=45, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)


class Author(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="author_profile",
    )
    pen_name = models.CharField(max_length=120)
    slug = models.SlugField(unique=True, blank=True, max_length=140)
    bio = models.TextField(blank=True)
    profile_picture = models.ImageField(
        upload_to="author_profiles/", blank=True, null=True
    )
    facebook_link = models.URLField(blank=True)
    instagram_link = models.URLField(blank=True)
    tiktok_link = models.URLField(blank=True)
    approved = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["pen_name"]

    def save(self, *args, **kwargs):
        if not self.slug:
            base_slug = slugify(self.pen_name) or "author"
            slug = base_slug
            counter = 1
            while Author.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug = f"{base_slug}-{counter}"
                counter += 1
            self.slug = slug
        super().save(*args, **kwargs)

    def __str__(self):
        return self.pen_name

    @property
    def published_story_count(self):
        return self.stories.filter(is_published=True).count()


class AuthorApplication(models.Model):
    full_name = models.CharField(max_length=120)
    pen_name = models.CharField(max_length=120)
    email = models.EmailField()
    phone_number = models.CharField(max_length=20)
    facebook_link = models.URLField(blank=True)
    audience_size = models.CharField(max_length=120, blank=True)
    genre = models.CharField(max_length=120, blank=True)
    sample_story = models.TextField(blank=True)
    approved = models.BooleanField(default=False)
    rejected = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.pen_name} ({self.full_name})"
