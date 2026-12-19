"""Numbers shown on the Studio dashboard (/dashboard/).

Each function returns ready-to-display figures for one part of the dashboard.
"""
from datetime import timedelta
from decimal import Decimal

from django.db.models import Count, Q, Sum
from django.db.models.functions import TruncDate
from django.utils import timezone

from shorts.models import ShortStory
from stories.models import ChapterRead, Purchase, Story, StoryCategory, StoryReaction


def get_platform_stats():


    """Headline totals: stories, shorts, views, revenue, purchases."""
    stories = Story.objects.all()
    shorts = ShortStory.objects.filter(published=True)
    purchases = Purchase.objects.all()

    from accounts.credits import credit_totals

    # Revenue = money received for approved credit purchases (1 credit = CREDIT_PRICE_TZS).
    total_revenue = credit_totals()["tzs_received"]
    story_views = stories.aggregate(total=Sum("views"))["total"] or 0
    short_views = shorts.aggregate(total=Sum("views"))["total"] or 0

    return {
        "total_stories": stories.filter(is_published=True).count(),
        "total_shorts": shorts.count(),
        "total_views": story_views + short_views,
        "total_revenue": total_revenue,
        "total_purchases": purchases.count(),
        "draft_stories": stories.filter(is_published=False).count(),
    }


def get_premium_stats():


    """How many readers have Premium now and whose Premium ends this week."""
    from accounts.models import User

    now = timezone.now()
    today = now.date()
    active = User.objects.filter(is_premium=True).filter(
        Q(premium_expires_at__gt=now)
        | Q(premium_expires_at__isnull=True, premium_end__gte=today)
    )
    return {
        "active_premium": active.count(),
        "expiring_soon": active.filter(
            Q(premium_expires_at__lte=now + timedelta(days=7))
            | Q(premium_expires_at__isnull=True, premium_end__lte=today + timedelta(days=7))
        ).order_by("premium_expires_at", "premium_end"),
        "total_users": User.objects.count(),
    }


def _annotated_stories():


    """Stories with sales, revenue and like counts attached."""
    return Story.objects.annotate(
        sales_count=Count("purchases", distinct=True),
        revenue=Sum("purchases__amount_paid"),
        likes_count=Count("reactions", filter=Q(reactions__value=StoryReaction.LIKE)),
    ).select_related("category")


def get_story_leaderboards():


    """Best performing story / short in each category of success."""
    stories = _annotated_stories().filter(is_published=True)
    best_views = stories.order_by("-views").first()
    best_revenue = stories.order_by("-revenue").first()
    fastest_growing = stories.order_by("-created_at").first()
    top_earning = list(stories.filter(revenue__gt=0).order_by("-revenue")[:10])
    best_short = ShortStory.objects.filter(published=True).order_by("-views").first()

    return {
        "best_views_story": best_views,
        "best_revenue_story": best_revenue,
        "fastest_growing_story": fastest_growing,
        "best_short": best_short,
        "top_earning_stories": top_earning,
    }


def get_revenue_trend(days=14):
    """TZS received from approved credit purchases per day, last `days` days with sales."""
    from accounts.credits import CREDIT_PRICE_TZS
    from accounts.models import CreditRequest

    rows = list(
        CreditRequest.objects.filter(status=CreditRequest.APPROVED)
        .annotate(day=TruncDate("decided_at"))
        .values("day")
        .annotate(credits=Sum("credits_granted"), count=Count("id"))
        .order_by("-day")[:days]
    )[::-1]
    for row in rows:
        row["total"] = row["credits"] * CREDIT_PRICE_TZS
    return rows


def get_reader_growth(days=14):


    """Number of purchases per day for the last `days` days."""
    rows = list(
        Purchase.objects.annotate(day=TruncDate("purchased_at"))
        .values("day")
        .annotate(count=Count("id"))
        .order_by("-day")[:days]
    )
    return rows[::-1]


def get_category_performance():


    """Views per genre (top 8)."""
    return list(
        StoryCategory.objects.annotate(
            story_count=Count("stories"),
            total_views=Sum("stories__views"),
        )
        .order_by("-total_views")[:8]
    )


def get_story_performance_chart():


    """Views and sales for the 8 most viewed stories."""
    return list(
        _annotated_stories()
        .filter(is_published=True)
        .order_by("-views")[:8]
        .values("title", "views", "sales_count")
    )


def get_story_monetization(story: Story) -> dict:


    """Everything about how one story earns: locks, clicks, sales, drop-off."""
    chapters = story.chapters.order_by("order")
    from stories.locking import FREE_CHAPTER_LIMIT

    locked_count = chapters.filter(order__gt=FREE_CHAPTER_LIMIT).count()
    unlocked_count = chapters.count() - locked_count
    purchase_count = story.purchases.count()
    revenue = story.purchases.aggregate(total=Sum("amount_paid"))["total"] or Decimal("0")
    locked_clicks = story.locked_chapter_clicks or 0
    conversion = (
        round((purchase_count / locked_clicks) * 100, 1) if locked_clicks else 0
    )

    chapter_stats = []
    prev_views = None
    for chapter in chapters:
        unique_readers = ChapterRead.objects.filter(chapter=chapter).count()
        drop_off = None
        if prev_views and prev_views > 0:
            drop_off = round(((prev_views - chapter.views) / prev_views) * 100, 1)
        chapter_stats.append(
            {
                "chapter": chapter,
                "unique_readers": unique_readers,
                "drop_off_rate": drop_off,
            }
        )
        prev_views = chapter.views

    return {
        "locked_count": locked_count,
        "unlocked_count": unlocked_count,
        "purchase_count": purchase_count,
        "revenue": revenue,
        "conversion_rate": conversion,
        "locked_clicks": locked_clicks,
        "purchase_attempts": story.purchase_attempts or 0,
        "chapter_stats": chapter_stats,
        "projected_revenue": story.price * max(locked_clicks - purchase_count, 0),
    }
