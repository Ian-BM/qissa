"""Counters behind the dashboard numbers for long stories.

Every function here ignores admins/owner numbers (see
core.utils.is_excluded_reader) so their own browsing never inflates the stats.
"""
from django.db.models import F

from core.utils import is_excluded_reader

from .models import Chapter, ChapterRead, Story, StoryAccess


def record_chapter_read(*, user, chapter: Chapter) -> None:
    """A reader opened a chapter: +1 chapter view, and remember who read it."""
    if is_excluded_reader(user):
        return
    Chapter.objects.filter(pk=chapter.pk).update(views=F("views") + 1)
    ChapterRead.objects.get_or_create(user=user, chapter=chapter)


def record_story_view(*, user, story: Story) -> bool:
    """Count one story view per reader (the number shown on story cards).

    Returns True when a new view was counted.
    """
    if is_excluded_reader(user):
        return False
    return StoryAccess.mark_view_if_needed(user=user, story=story)


def record_locked_chapter_click(*, story: Story, user=None) -> None:
    """A reader without Premium tapped a locked chapter (interest signal)."""
    if is_excluded_reader(user):
        return
    Story.objects.filter(pk=story.pk).update(
        locked_chapter_clicks=F("locked_chapter_clicks") + 1
    )


def record_purchase_attempt(*, story: Story, user=None) -> None:
    """A reader reached the paywall page for this story."""
    if is_excluded_reader(user):
        return
    Story.objects.filter(pk=story.pk).update(
        purchase_attempts=F("purchase_attempts") + 1
    )
