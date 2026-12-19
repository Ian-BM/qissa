"""The ONE place that decides "can this reader see chapter N of this story".

Chapters 1..FREE_CHAPTER_LIMIT of every long story are free. Every later
chapter is locked until the reader owns the whole book. A reader owns it when:
  * they spent 1 credit on it (StoryUnlock), or
  * an admin granted it by hand (StoryAccess, dashboard "Access" page), or
  * they still have an old Premium subscription that has not run out, or
  * they are staff, a dashboard admin or one of the owner numbers.
Short stories (shorts app) are always free and never pass through here.
"""
FREE_CHAPTER_LIMIT = 4


def default_chapter_locked(order: int) -> bool:
    """Value for the old per-chapter `is_locked` flag (kept for the dashboard stats)."""
    return order > FREE_CHAPTER_LIMIT


def chapter_requires_unlock(chapter) -> bool:
    """True for chapter 5 and later."""
    return chapter.order > FREE_CHAPTER_LIMIT


def reads_everything_free(user) -> bool:
    """Staff, admins, owner numbers and grandfathered Premium read every chapter."""
    from core.utils import is_excluded_reader  # staff + ADMIN_PHONES + owner numbers

    if not getattr(user, "is_authenticated", False):
        return False
    return is_excluded_reader(user) or user.is_subscription_active()


def user_owns_story(user, story) -> bool:
    """True when every chapter of `story` is open to this reader."""
    if not getattr(user, "is_authenticated", False):
        return False
    if reads_everything_free(user):
        return True
    from .models import StoryAccess, StoryUnlock

    return (
        StoryUnlock.objects.filter(user=user, story=story).exists()
        or StoryAccess.objects.filter(user=user, story=story).exists()
    )


def user_has_chapter_access(user, chapter) -> bool:
    """Can this reader see this chapter?"""
    if not chapter_requires_unlock(chapter):
        return True
    return user_owns_story(user, chapter.story)
