"""Database tables for long stories.

  StoryCategory  genre (Mapenzi, Drama, ...), used by the homepage filters
  Story          a serialised story with cover, price and view counters
  Chapter        one chapter of a story; chapters after FREE_CHAPTER_LIMIT are locked (stories/locking.py)
  ChapterRead    which reader read which chapter (dashboard reader stats)
  ChapterAccess  (legacy) access to a single chapter
  StoryAccess    a reader's manual access to a whole story + view marker
  StoryUnlock    a reader paid 1 credit and owns the whole book for good
  StoryComment / StoryReaction   comments and likes/dislikes
  Purchase / WriterEarning / PayoutRequest   per-story sales and author money
"""
import math
import re

from django.conf import settings
from django.db import models
from django.db.models import F
from django.utils import timezone
from django.utils.text import slugify


class StoryCategory(models.Model):
    name = models.CharField(max_length=80, unique=True)
    slug = models.SlugField(unique=True, blank=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "Story categories"

    def save(self, *args, **kwargs):
        if not self.slug:
            base_slug = slugify(self.name)
            slug = base_slug
            counter = 1
            while StoryCategory.objects.filter(slug=slug).exists():
                slug = f"{base_slug}-{counter}"
                counter += 1
            self.slug = slug
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class Story(models.Model):
    title = models.CharField(max_length=255)
    slug = models.SlugField(unique=True, blank=True)
    description = models.TextField()
    cover = models.ImageField(upload_to="story_covers/", blank=True, null=True)
    category = models.ForeignKey(
        StoryCategory,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="stories",
    )
    author = models.ForeignKey(
        "accounts.Author",
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="stories",
    )

    price = models.DecimalField(max_digits=8, decimal_places=2, default=0)

    views = models.PositiveIntegerField(default=0)
    locked_chapter_clicks = models.PositiveIntegerField(default=0)
    purchase_attempts = models.PositiveIntegerField(default=0)
    is_published = models.BooleanField(default=False)
    is_completed = models.BooleanField(
        default=False,
        help_text="Mark as completed when the series has ended.",
    )
    is_featured = models.BooleanField(
        default=False,
        help_text="Show as the hero story on the homepage.",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def save(self, *args, **kwargs):
        if not self.slug:
            base_slug = slugify(self.title)
            slug = base_slug
            counter = 1
            while Story.objects.filter(slug=slug).exists():
                slug = f"{base_slug}-{counter}"
                counter += 1
            self.slug = slug
        super().save(*args, **kwargs)

    def __str__(self):
        return self.title

    @property
    def estimated_read_minutes(self):
        words = sum(
            len(re.findall(r"\w+", chapter.content or ""))
            for chapter in self.chapters.all()
        )
        return max(1, math.ceil(words / 200))

    @property
    def has_locked_chapters(self):
        from .locking import FREE_CHAPTER_LIMIT

        return any(chapter.order > FREE_CHAPTER_LIMIT for chapter in self.chapters.all())


class Chapter(models.Model):
    story = models.ForeignKey(
        Story,
        on_delete=models.CASCADE,
        related_name="chapters"
    )
    title = models.CharField(max_length=255)
    content = models.TextField()
    order = models.PositiveIntegerField()
    is_locked = models.BooleanField(default=False)
    views = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("story", "order")
        ordering = ["order"]

    def __str__(self):
        return f"{self.story.title} — Chapter {self.order}: {self.title}"

    @property
    def reading_time_minutes(self):
        words = len(re.findall(r"\w+", self.content or ""))
        return max(1, math.ceil(words / 200))


class ChapterRead(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    chapter = models.ForeignKey(Chapter, on_delete=models.CASCADE, related_name="reads")
    read_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("user", "chapter")
        ordering = ["-read_at"]


class ChapterAccess(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    chapter = models.ForeignKey(Chapter, on_delete=models.CASCADE)
    granted_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("user", "chapter")


class StoryAccess(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    story = models.ForeignKey(Story, on_delete=models.CASCADE, related_name="access_grants")
    granted_at = models.DateTimeField(auto_now_add=True)
    view_counted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = ("user", "story")

    def __str__(self):
        return f"{self.user} -> {self.story}"

    @classmethod
    def mark_view_if_needed(cls, *, user, story):
        """Count one story view for this reader, the first time only.

        Returns True when a view was added.
        """
        marked = cls.objects.filter(
            user=user,
            story=story,
            view_counted_at__isnull=True,
        ).update(view_counted_at=timezone.now())

        if marked:
            Story.objects.filter(id=story.id).update(views=F("views") + 1)
            return True

        return False


class StoryUnlock(models.Model):
    """A reader spent 1 credit on this story: every chapter, now and later, is theirs."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="story_unlocks")
    story = models.ForeignKey(Story, on_delete=models.CASCADE, related_name="unlocks")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "story"], name="one_unlock_per_reader_story")
        ]

    def __str__(self):
        return f"{self.user} -> {self.story}"


class StoryComment(models.Model):
    story = models.ForeignKey(Story, on_delete=models.CASCADE, related_name="comments")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    body = models.TextField(max_length=1200)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.user} on {self.story}"


class StoryReaction(models.Model):
    LIKE = 1
    DISLIKE = -1
    REACTION_CHOICES = (
        (LIKE, "Like"),
        (DISLIKE, "Dislike"),
    )

    story = models.ForeignKey(Story, on_delete=models.CASCADE, related_name="reactions")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    value = models.SmallIntegerField(choices=REACTION_CHOICES)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("story", "user")
        ordering = ["-updated_at"]

    def __str__(self):
        return f"{self.user} -> {self.story} ({self.value})"


class Purchase(models.Model):
    reader = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="purchases",
    )
    story = models.ForeignKey(Story, on_delete=models.CASCADE, related_name="purchases")
    amount_paid = models.DecimalField(max_digits=10, decimal_places=2)
    payment_reference = models.CharField(max_length=255, blank=True)
    purchased_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-purchased_at"]
        unique_together = ("reader", "story")

    def __str__(self):
        return f"{self.reader} purchased {self.story}"


class WriterEarning(models.Model):
    author = models.ForeignKey(
        "accounts.Author",
        on_delete=models.CASCADE,
        related_name="earnings",
    )
    purchase = models.OneToOneField(
        Purchase,
        on_delete=models.CASCADE,
        related_name="writer_earning",
    )
    story = models.ForeignKey(Story, on_delete=models.CASCADE, related_name="earnings")
    gross_amount = models.DecimalField(max_digits=10, decimal_places=2)
    writer_share = models.DecimalField(max_digits=10, decimal_places=2)
    qissa_share = models.DecimalField(max_digits=10, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.author} earned {self.writer_share} from {self.story}"


class PayoutRequest(models.Model):
    STATUS_PENDING = "Pending"
    STATUS_APPROVED = "Approved"
    STATUS_REJECTED = "Rejected"
    STATUS_PAID = "Paid"
    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending"),
        (STATUS_APPROVED, "Approved"),
        (STATUS_REJECTED, "Rejected"),
        (STATUS_PAID, "Paid"),
    ]

    author = models.ForeignKey(
        "accounts.Author",
        on_delete=models.CASCADE,
        related_name="payout_requests",
    )
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    mobile_number = models.CharField(max_length=20)
    status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.author} — {self.amount} ({self.status})"