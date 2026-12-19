from django.test import TestCase
from django.urls import reverse
from shorts.models import ShortStory
from stories.models import Story, StoryCategory


class HomepageTests(TestCase):
    def setUp(self):
        self.category = StoryCategory.objects.create(name="Mapenzi", slug="mapenzi")
        self.story = Story.objects.create(title="Long story", description="Test", is_published=True,
                                          category=self.category, views=10)
        self.short = ShortStory.objects.create(title="Short story", content="Test", published=True)
        Story.objects.create(title="Hidden draft", description="Test", is_published=False)

    def test_shorts_appear_before_long_stories_with_shared_compact_cards(self):
        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 200)
        body = response.content.decode().split("<main", 1)[1].split("</main>", 1)[0]
        self.assertLess(body.index("Simulizi Fupi"), body.index("Simulizi Ndefu"))
        self.assertContains(response, 'class="home-story-grid"', count=2)
        self.assertContains(response, reverse("short_detail", args=[self.short.slug]))
        self.assertContains(response, reverse("story_detail", args=[self.story.slug]))
        self.assertContains(response, reverse("short_list"))
        self.assertContains(response, reverse("stories_list"))
        self.assertNotContains(response, "Hidden draft")

    def test_filters_and_pagination_preserve_visibility_and_short_section(self):
        for filter_name in ["mpya", "maarufu", "mapenzi"]:
            response = self.client.get(reverse("home"), {"filter": filter_name})
            self.assertEqual(response.status_code, 200)
            self.assertContains(response, "Long story")
            self.assertContains(response, "Short story")
        for index in range(31):
            Story.objects.create(title=f"Extra {index}", description="Test", is_published=True)
        response = self.client.get(reverse("home"), {"filter": "maarufu"})
        self.assertContains(response, "?page=2&filter=maarufu")
        response = self.client.get(reverse("home"), {"filter": "maarufu", "page": 2})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["stories"].number, 2)

    def test_credits_page_shows_price_quick_buttons_and_payment_number(self):
        response = self.client.get(reverse("buy_credits"))
        self.assertContains(response, "Nunua Credits")
        self.assertContains(response, "TZS <span data-credit-total>1,000</span>", html=False)
        for amount in (1, 3, 5, 10):
            self.assertContains(response, f'data-credit-quick="{amount}"')
        self.assertContains(response, "0621 932 919")
        self.assertRedirects(self.client.get("/premium/"), reverse("buy_credits"))
