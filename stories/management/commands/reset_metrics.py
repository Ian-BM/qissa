"""Start the public numbers again from zero.

Run:  python manage.py reset_metrics          (asks you to confirm)
      python manage.py reset_metrics --yes    (no question, for scripts)

What it resets
  * views on every long story, chapter and short story
  * the "already counted" markers, so each reader is counted again once
  * the per-chapter reader records behind the dashboard "unique readers"

What it never touches
  * Premium subscriptions, paid story access, purchases and payments
  * likes, reactions and comments
  * the stories themselves
"""
from django.core.management.base import BaseCommand
from django.db import transaction

from shorts.models import ShortStory, ShortStoryView
from stories.models import Chapter, ChapterRead, Story, StoryAccess


class Command(BaseCommand):
    help = "Reset story, chapter and short view counts to zero (keeps access, payments, likes)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--yes",
            action="store_true",
            help="Skip the confirmation question.",
        )

    def handle(self, *args, **options):
        if not options["yes"]:
            answer = input(
                "This will reset ALL story/chapter/short view counts to 0. Continue? [y/N]: "
            )
            if answer.strip().lower() not in ("y", "yes"):
                self.stdout.write(self.style.WARNING("Cancelled. Nothing was changed."))
                return

        # One transaction: either every number is reset or none is.
        with transaction.atomic():
            stories = Story.objects.update(views=0)
            chapters = Chapter.objects.update(views=0)
            shorts = ShortStory.objects.update(views=0)

            # Forget who was already counted, WITHOUT removing their access.
            story_marks = StoryAccess.objects.exclude(view_counted_at__isnull=True).update(
                view_counted_at=None
            )
            # These two tables only exist for counting, so they can be emptied.
            short_marks, _ = ShortStoryView.objects.all().delete()
            chapter_reads, _ = ChapterRead.objects.all().delete()

        self.stdout.write(self.style.SUCCESS(
            "Reset complete:\n"
            f"  Long stories set to 0 views:   {stories}\n"
            f"  Chapters set to 0 views:       {chapters}\n"
            f"  Short stories set to 0 views:  {shorts}\n"
            f"  Reader markers cleared:        {story_marks + short_marks + chapter_reads}\n"
            "Premium, paid access, payments, likes and comments were not touched."
        ))
