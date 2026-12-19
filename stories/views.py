"""Reader pages for long stories (simulizi ndefu).

  story_detail    /story/<slug>/        cover, description and chapter list
  story_react     like / dislike a story
  chapter_reader  /chapter/<id>/        read one chapter (checks the lock)
  payment_page    locked screen: "Fungua kitabu kwa credit 1"
  story_unlock    POST: spend 1 credit to own the whole book

Which chapters are locked is decided in stories/locking.py.
View counting lives in stories/reader_stats.py.
"""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from accounts.credits import CreditError, unlock_story

from .locking import (
    FREE_CHAPTER_LIMIT,
    chapter_requires_unlock,
    user_has_chapter_access,
    user_owns_story,
)
from .models import Chapter, Story, StoryReaction
from .reader_stats import (
    record_chapter_read,
    record_locked_chapter_click,
    record_purchase_attempt,
    record_story_view,
)


@require_http_methods(["GET"])
def story_detail(request, slug):
    """The public page of one story: details, chapters and related stories."""
    story = get_object_or_404(
        Story.objects.select_related("category", "author").annotate(
            likes_count=Count("reactions", filter=Q(reactions__value=StoryReaction.LIKE)),
            dislikes_count=Count(
                "reactions", filter=Q(reactions__value=StoryReaction.DISLIKE)
            ),
            chapter_count=Count("chapters", distinct=True),
        ),
        slug=slug,
    )

    chapters = story.chapters.all()
    has_story_access = user_owns_story(request.user, story)
    current_reaction = None
    if request.user.is_authenticated:
        current_reaction = (
            StoryReaction.objects.filter(story=story, user=request.user)
            .values_list("value", flat=True)
            .first()
        )

    related = (
        Story.objects.filter(is_published=True)
        .exclude(id=story.id)
        .select_related("category", "author")
        .annotate(
            likes_count=Count(
                "reactions", filter=Q(reactions__value=StoryReaction.LIKE)
            ),
            chapter_count=Count("chapters", distinct=True),
        )
    )
    if story.category_id:
        related = related.filter(category_id=story.category_id)
    related = related.order_by("-created_at")[:6]

    sales_count = story.purchases.count()
    story_url = request.build_absolute_uri()
    whatsapp_text = f"Hadithi hii imenivutia sana. Soma hapa: {story_url}"

    return render(
        request,
        "stories/story_detail.html",
        {
            "story": story,
            "chapters": chapters,
            "total_chapters": story.chapter_count,
            "free_chapter_limit": FREE_CHAPTER_LIMIT,
            "has_story_access": has_story_access,
            "current_reaction": current_reaction,
            "related_stories": related,
            "sales_count": sales_count,
            "story_url": story_url,
            "whatsapp_text": whatsapp_text,
        },
    )


@login_required
@require_http_methods(["POST"])
def story_react(request, slug):
    """Save the reader's like or dislike for a story (one per reader)."""
    story = get_object_or_404(Story, slug=slug)
    reaction = request.POST.get("reaction")
    if reaction not in {"like", "dislike"}:
        return redirect("story_detail", slug=slug)

    value = StoryReaction.LIKE if reaction == "like" else StoryReaction.DISLIKE
    StoryReaction.objects.update_or_create(
        story=story,
        user=request.user,
        defaults={"value": value},
    )
    return redirect("story_detail", slug=slug)


@login_required
@require_http_methods(["GET"])
def chapter_reader(request, id):
    """Show one chapter to a logged-in reader.

    Locked chapters need Premium (or a manual grant); readers without it are
    sent to the paywall. Also counts the read and remembers where the reader is.
    """
    chapter = get_object_or_404(
        Chapter.objects.select_related("story", "story__category"),
        id=id,
    )
    story = chapter.story

    # Lock check (stories/locking.py decides)
    if chapter_requires_unlock(chapter):
        if not user_has_chapter_access(request.user, chapter):
            record_locked_chapter_click(story=story, user=request.user)
            return redirect("payment_page", story_id=story.id)

        record_story_view(user=request.user, story=story)

    if request.user.is_authenticated:
        record_chapter_read(user=request.user, chapter=chapter)
        User = request.user.__class__
        User.objects.filter(pk=request.user.pk).update(
            last_read_story=story, last_read_chapter=chapter
        )

    prev_chapter = (
        Chapter.objects.filter(story=story, order__lt=chapter.order)
        .order_by("-order")
        .first()
    )
    next_chapter = (
        Chapter.objects.filter(story=story, order__gt=chapter.order)
        .order_by("order")
        .first()
    )
    chapters = Chapter.objects.filter(story=story).order_by("order")
    has_story_access = user_owns_story(request.user, story)
    next_chapter_locked = bool(
        next_chapter and chapter_requires_unlock(next_chapter) and not has_story_access
    )

    related = Story.objects.filter(
        is_published=True,
    ).exclude(id=story.id).select_related("category", "author").annotate(
        likes_count=Count("reactions", filter=Q(reactions__value=StoryReaction.LIKE)),
        chapter_count=Count("chapters", distinct=True),
    )
    if story.category_id:
        related = related.filter(category_id=story.category_id)
    related = related.order_by("-created_at")[:8]

    chapter_url = request.build_absolute_uri()
    share_text = f"{story.title} — Soma sura hii kwenye Qissa: {chapter_url}"

    return render(
        request,
        "stories/chapter_reader.html",
        {
            "chapter": chapter,
            "prev_chapter": prev_chapter,
            "next_chapter": next_chapter,
            "next_chapter_locked": next_chapter_locked,
            "chapters": chapters,
            "related": related,
            "share_text": share_text,
            "has_story_access": has_story_access,
            "free_chapter_limit": FREE_CHAPTER_LIMIT,
        },
    )

@login_required
@require_http_methods(["GET"])
def payment_page(request, story_id):
    """Locked screen: open the whole book for 1 credit, or go buy credits."""
    story = get_object_or_404(
        Story.objects.annotate(chapter_count=Count("chapters", distinct=True)),
        id=story_id,
    )
    if user_owns_story(request.user, story):
        return redirect("story_detail", slug=story.slug)
    record_purchase_attempt(story=story, user=request.user)

    return render(
        request,
        "payment/paywall.html",
        {
            "story": story,
            "free_chapter_limit": FREE_CHAPTER_LIMIT,
            "remaining_chapters": max(story.chapter_count - FREE_CHAPTER_LIMIT, 0),
        },
    )


@login_required
@require_http_methods(["POST"])
def story_unlock(request, story_id):
    """Spend 1 credit on this book, then open its first locked chapter."""
    story = get_object_or_404(Story, id=story_id, is_published=True)
    try:
        unlock_story(request.user, story)
    except CreditError as exc:
        messages.error(request, str(exc))
        return redirect("buy_credits")

    first_locked = story.chapters.filter(order__gt=FREE_CHAPTER_LIMIT).order_by("order").first()
    if first_locked:
        return redirect("chapter_reader", id=first_locked.id)
    return redirect("story_detail", slug=story.slug)
