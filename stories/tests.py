from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .models import Chapter, Story, StoryAccess


class PaidViewCountingTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            phone="+255712345678",
            name="Reader One",
        )
        self.story = Story.objects.create(
            title="Paid Story",
            description="Story used for paid view tests.",
            price=3000,
            is_published=True,
        )
        self.chapter_five = Chapter.objects.create(
            story=self.story,
            title="Chapter Five",
            content="Paid content",
            order=5,
            is_locked=True,
        )

    def test_story_detail_does_not_increment_views(self):
        self.assertEqual(self.story.views, 0)

        response = self.client.get(reverse("story_detail", args=[self.story.slug]))
        self.assertEqual(response.status_code, 200)

        self.story.refresh_from_db()
        self.assertEqual(self.story.views, 0)

    def test_mark_view_if_needed_counts_only_once(self):
        StoryAccess.objects.create(user=self.user, story=self.story)

        first_mark = StoryAccess.mark_view_if_needed(user=self.user, story=self.story)
        second_mark = StoryAccess.mark_view_if_needed(user=self.user, story=self.story)

        self.assertTrue(first_mark)
        self.assertFalse(second_mark)

        self.story.refresh_from_db()
        self.assertEqual(self.story.views, 1)

    def test_opening_paid_chapter_counts_view_once_for_existing_access(self):
        StoryAccess.objects.create(user=self.user, story=self.story)
        self.client.force_login(self.user)

        first_open = self.client.get(reverse("chapter_reader", args=[self.chapter_five.id]))
        second_open = self.client.get(reverse("chapter_reader", args=[self.chapter_five.id]))

        self.assertEqual(first_open.status_code, 200)
        self.assertEqual(second_open.status_code, 200)

        self.story.refresh_from_db()
        self.assertEqual(self.story.views, 1)


class OwnerViewsNotCountedTests(TestCase):
    """The owner's / staff's own reading must not inflate the statistics."""

    def setUp(self):
        from shorts.models import ShortStory

        User = get_user_model()
        self.reader = User.objects.create_user(phone="0712345678", name="Reader")
        self.owner = User.objects.create_user(phone="+255621932919", name="Owner")
        self.staff = User.objects.create_user(phone="0711111111", name="Staff")
        self.staff.is_staff = True
        self.staff.save(update_fields=["is_staff"])
        self.story = Story.objects.create(title="Story", description="d", is_published=True)
        self.free = Chapter.objects.create(story=self.story, title="One", content="x", order=1)
        self.locked = Chapter.objects.create(
            story=self.story, title="Five", content="x", order=5, is_locked=True)
        self.short = ShortStory.objects.create(title="Short", content="x", published=True)

    def open_everything_as(self, user):
        StoryAccess.objects.get_or_create(user=user, story=self.story)
        self.client.force_login(user)
        self.client.get(reverse("chapter_reader", args=[self.free.id]))
        self.client.get(reverse("chapter_reader", args=[self.locked.id]))
        self.client.get(reverse("short_detail", args=[self.short.slug]))
        for item in (self.story, self.free, self.short):
            item.refresh_from_db()
        return self.story.views, self.free.views, self.short.views

    def test_owner_and_staff_are_not_counted_but_readers_are(self):
        self.assertEqual(self.open_everything_as(self.owner), (0, 0, 0))
        self.assertEqual(self.open_everything_as(self.staff), (0, 0, 0))
        self.assertEqual(self.open_everything_as(self.reader), (1, 1, 1))

    def test_owner_does_not_count_as_paywall_interest(self):
        self.client.force_login(self.owner)
        self.client.get(reverse("chapter_reader", args=[self.locked.id]), follow=True)
        self.story.refresh_from_db()
        self.assertEqual((self.story.locked_chapter_clicks, self.story.purchase_attempts), (0, 0))

    def test_reset_metrics_command_zeroes_views(self):
        from django.core.management import call_command

        self.open_everything_as(self.reader)
        call_command("reset_metrics", "--yes", verbosity=0)
        for item in (self.story, self.free, self.short):
            item.refresh_from_db()
            self.assertEqual(item.views, 0)
        self.assertTrue(StoryAccess.objects.filter(user=self.reader).exists())  # access kept
        self.assertEqual(self.open_everything_as(self.reader), (1, 1, 1))       # counts again
