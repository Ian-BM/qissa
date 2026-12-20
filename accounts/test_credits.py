"""Credits, unlocking books, approvals, the ledger and admin login."""
from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.credits import (
    CreditError,
    admin_adjust,
    approve_request,
    create_request,
    ledger_mismatches,
    unlock_story,
)
from accounts.models import CreditRequest, CreditTransaction, User
from accounts.testing import login_admin
from core.utils import ADMIN_SESSION_KEY
from notifications.models import Notification, PushSubscription
from stories.locking import user_has_chapter_access
from stories.models import Chapter, Story, StoryUnlock


def make_story(title="Kitabu", chapters=6):
    story = Story.objects.create(title=title, description="d", is_published=True)
    for order in range(1, chapters + 1):
        Chapter.objects.create(story=story, title=f"Sura {order}", content="x", order=order)
    return story


@override_settings(ADMIN_PHONES=["0754938633"], EXCLUDED_READER_PHONES=["0754938633", "0621932919"])
class CreditTests(TestCase):
    def setUp(self):
        self.reader = User.objects.create_user("0712345678", "Msomaji")
        self.admin = User.objects.create_user("0754938633", "Admin")
        self.story = make_story()
        self.chapter5 = self.story.chapters.get(order=5)

    def give(self, n):
        req = create_request(self.reader, credits=n, reference="QK12AB")
        approve_request(req.pk, credits=n, admin=self.admin)
        self.reader.refresh_from_db()

    def test_whatsapp_confirm_goes_to_payment_number(self):
        self.client.force_login(self.reader)
        page = self.client.get(reverse("buy_credits"))
        self.assertContains(page, "https://wa.me/255621932919?text=")
        self.assertContains(page, "0712345678")
        self.assertNotContains(page, "754938633")

    def test_chapters_1_to_4_free_and_5_locked(self):
        for chapter in self.story.chapters.all():
            self.assertEqual(user_has_chapter_access(self.reader, chapter), chapter.order <= 4)

    def test_unlock_charges_exactly_once_and_opens_whole_book(self):
        self.give(2)
        self.assertTrue(unlock_story(self.reader, self.story))
        self.assertFalse(unlock_story(self.reader, self.story))  # second click
        self.reader.refresh_from_db()
        self.assertEqual(self.reader.credit_balance, 1)
        self.assertEqual(StoryUnlock.objects.filter(user=self.reader, story=self.story).count(), 1)
        self.assertEqual(CreditTransaction.objects.filter(reason="STORY_UNLOCK").count(), 1)
        later = Chapter.objects.create(story=self.story, title="Mpya", content="x", order=7)
        self.assertTrue(user_has_chapter_access(self.reader, later))  # future chapters too

    def test_unlock_view_twice_charges_once(self):
        self.give(1)
        self.client.force_login(self.reader)
        url = reverse("story_unlock", args=[self.story.id])
        self.assertRedirects(self.client.post(url), reverse("chapter_reader", args=[self.chapter5.id]))
        self.client.post(url)
        self.reader.refresh_from_db()
        self.assertEqual(self.reader.credit_balance, 0)
        self.assertEqual(self.client.get(reverse("chapter_reader", args=[self.chapter5.id])).status_code, 200)

    def test_no_negative_balance(self):
        with self.assertRaises(CreditError):
            unlock_story(self.reader, self.story)
        with self.assertRaises(CreditError):
            admin_adjust(self.reader, amount=-1, admin=self.admin)
        self.reader.refresh_from_db()
        self.assertEqual(self.reader.credit_balance, 0)
        self.assertFalse(StoryUnlock.objects.exists())
        self.assertFalse(CreditTransaction.objects.exists())

    def test_zero_credits_locked_screen_links_to_buy(self):
        self.client.force_login(self.reader)
        response = self.client.get(reverse("chapter_reader", args=[self.chapter5.id]))
        self.assertRedirects(response, reverse("payment_page", args=[self.story.id]))
        page = self.client.get(reverse("payment_page", args=[self.story.id]))
        self.assertContains(page, reverse("buy_credits"))
        self.assertNotContains(page, "Fungua kitabu kwa credit 1")
        response = self.client.post(reverse("story_unlock", args=[self.story.id]))
        self.assertRedirects(response, reverse("buy_credits"))

    def test_approval_is_idempotent_and_admin_may_change_credits(self):
        req = create_request(self.reader, credits=5, reference="QK12AB")
        _, first = approve_request(req.pk, credits=3, admin=self.admin)
        _, second = approve_request(req.pk, credits=3, admin=self.admin)
        self.assertTrue(first)
        self.assertFalse(second)
        self.reader.refresh_from_db()
        self.assertEqual(self.reader.credit_balance, 3)
        req.refresh_from_db()
        self.assertEqual((req.status, req.credits_granted), ("APPROVED", 3))

    def test_dashboard_approve_double_post_grants_once(self):
        req = create_request(self.reader, credits=2, reference="QK12AB")
        login_admin(self.client, self.admin)
        url = reverse("credit_request_approve", args=[req.pk])
        self.client.post(url, {"credits": 2})
        self.client.post(url, {"credits": 2})
        self.reader.refresh_from_db()
        self.assertEqual(self.reader.credit_balance, 2)

    def test_rejected_request_cannot_be_approved(self):
        req = create_request(self.reader, credits=2, reference="QK12AB")
        login_admin(self.client, self.admin)
        self.client.post(reverse("credit_request_reject", args=[req.pk]), {"reason": "Hakuna malipo"})
        self.client.post(reverse("credit_request_approve", args=[req.pk]), {"credits": 2})
        self.reader.refresh_from_db()
        self.assertEqual(self.reader.credit_balance, 0)
        note = Notification.objects.filter(user=self.reader).first()
        self.assertIn("Hakuna malipo", note.body)

    def test_ledger_always_equals_balance(self):
        self.give(3)
        unlock_story(self.reader, self.story)
        admin_adjust(self.reader, amount=2, admin=self.admin)
        admin_adjust(self.reader, amount=-1, admin=self.admin)
        self.reader.refresh_from_db()
        self.assertEqual(self.reader.credit_balance, 3)
        self.assertEqual(ledger_mismatches(), [])
        User.objects.filter(pk=self.reader.pk).update(credit_balance=99)  # tampering is detected
        self.assertEqual(len(ledger_mismatches()), 1)

    def test_pending_requests_are_limited(self):
        for _ in range(3):
            create_request(self.reader, credits=1, reference="REF")
        with self.assertRaises(CreditError):
            create_request(self.reader, credits=1, reference="REF")

    def test_request_uses_server_price_and_login_phone_and_notifies_admin(self):
        self.client.force_login(self.reader)
        self.client.post(reverse("buy_credits"), {"credits": 3, "reference": "QK12AB", "amount": 1, "phone": "0700000000"})
        req = CreditRequest.objects.get()
        self.assertEqual((req.credits, req.amount_tzs, req.phone, req.status), (3, 3000, "0712345678", "PENDING"))
        self.assertTrue(Notification.objects.filter(user=self.admin, title="Ombi jipya la credits").exists())

    def test_approval_notifies_reader_with_balance(self):
        self.give(4)
        note = Notification.objects.filter(user=self.reader).first()
        self.assertEqual(note.body, "Credits 4 zimeongezwa. Salio lako: 4")

    def test_reader_cannot_reach_dashboard(self):
        self.client.force_login(self.reader)
        for name in ["dashboard_home", "dashboard_credits", "dashboard_broadcast"]:
            self.assertEqual(self.client.get(reverse(name)).status_code, 403)
        req = create_request(self.reader, credits=5, reference="X")
        self.client.post(reverse("credit_request_approve", args=[req.pk]), {"credits": 5})
        self.client.post(reverse("credits_adjust"), {"phone": "0712345678", "credits": 50})
        self.reader.refresh_from_db()
        self.assertEqual(self.reader.credit_balance, 0)

    def test_owner_numbers_and_staff_read_free(self):
        owner = User.objects.create_user("+255621932919", "Owner")
        staff = User.objects.create_user("0711111111", "Staff")
        staff.is_staff = True
        staff.save(update_fields=["is_staff"])
        for user in (owner, staff, self.admin):
            self.assertTrue(user_has_chapter_access(user, self.chapter5))

    def test_grandfathered_premium_still_reads_until_expiry(self):
        self.reader.is_premium = True
        self.reader.premium_expires_at = timezone.now() + timedelta(days=2)
        self.reader.save()
        self.assertTrue(user_has_chapter_access(self.reader, self.chapter5))
        self.reader.premium_expires_at = timezone.now() - timedelta(seconds=1)
        self.reader.save()
        self.assertFalse(user_has_chapter_access(self.reader, self.chapter5))


@override_settings(ADMIN_PHONES=["0754938633"])
class AdminLoginTests(TestCase):
    password = "Qissa-admin-test-1"

    def setUp(self):
        self.admin = User.objects.create_user("0754938633", "Admin")

    def test_admin_without_password_gets_no_session(self):
        response = self.client.post(reverse("login"), {"phone": "0754938633"})
        self.assertContains(response, "set_admin_password")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_phone_alone_never_opens_dashboard(self):
        self.admin.set_password(self.password)
        self.admin.save()
        response = self.client.post(reverse("login"), {"phone": "+255754938633"})
        self.assertTrue(response.url.startswith(reverse("admin_password")))
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertNotEqual(self.client.get(reverse("dashboard_credits")).status_code, 200)

    def test_password_step_opens_dashboard(self):
        self.admin.set_password(self.password)
        self.admin.save()
        self.client.post(reverse("login"), {"phone": "0754938633"})
        self.client.post(reverse("admin_password"), {"password": self.password})
        self.assertEqual(self.client.session[ADMIN_SESSION_KEY], self.admin.pk)
        self.assertEqual(self.client.get(reverse("dashboard_credits")).status_code, 200)

    def test_session_without_password_step_is_refused(self):
        """Any other way of getting a session (old phone-only session, /admin/ login) is not enough."""
        self.admin.set_password(self.password)
        self.admin.save()
        self.client.force_login(self.admin)
        response = self.client.get(reverse("dashboard_credits"))
        self.assertRedirects(response, f"{reverse('login')}?next={reverse('dashboard_credits')}",
                             fetch_redirect_response=False)

    def test_admin_with_no_password_is_blocked_from_dashboard(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse("dashboard_credits"))
        self.assertEqual(response.status_code, 403)
        self.assertIn(b"set_admin_password", response.content)

    def test_admin_number_cannot_be_registered(self):
        self.admin.delete()
        self.client.post(reverse("register"), {"name": "X", "phone": "0754938633"})
        self.assertFalse(User.objects.filter(phone="0754938633").exists())

    def test_failed_passwords_are_rate_limited(self):
        self.admin.set_password(self.password)
        self.admin.save()
        self.client.post(reverse("login"), {"phone": "0754938633"})
        for _ in range(5):
            self.client.post(reverse("admin_password"), {"password": "wrong"})
        response = self.client.post(reverse("admin_password"), {"password": self.password})
        self.assertEqual(response.status_code, 429)
        self.assertNotIn(ADMIN_SESSION_KEY, self.client.session)
        later = timezone.now() + timedelta(minutes=16)
        with patch("accounts.views.timezone.now", return_value=later):
            self.client.post(reverse("admin_password"), {"password": self.password})
        self.assertEqual(self.client.session[ADMIN_SESSION_KEY], self.admin.pk)

    def test_reader_login_is_unchanged(self):
        reader = User.objects.create_user("0712345678", "Msomaji")
        self.client.post(reverse("login"), {"phone": "0712345678"})
        self.assertEqual(int(self.client.session["_auth_user_id"]), reader.pk)


@override_settings(VAPID_PUBLIC_KEY="pub", VAPID_PRIVATE_KEY="priv")
class PushTests(TestCase):
    def setUp(self):
        self.reader = User.objects.create_user("0712345678", "Msomaji")
        self.sub = PushSubscription.objects.create(
            user=self.reader, endpoint="https://push.example/abc", p256dh="k", auth="a")

    def test_inbox_kept_when_push_fails_and_gone_devices_removed(self):
        from pywebpush import WebPushException

        from notifications.services import notify

        class Gone:
            status_code = 410

        with patch("pywebpush.webpush", side_effect=WebPushException("gone", response=Gone())):
            with self.captureOnCommitCallbacks(execute=True):
                notify(self.reader, title="Habari", body="Mwili", link="/akaunti/")
        self.assertTrue(Notification.objects.filter(user=self.reader, title="Habari").exists())
        self.assertFalse(PushSubscription.objects.exists())

    def test_foreign_links_are_dropped(self):
        from notifications.services import notify

        note = notify(self.reader, title="x", link="https://evil.example/", push=False)
        self.assertEqual(note.link, "")
        note = notify(self.reader, title="x", link="//evil.example/", push=False)
        self.assertEqual(note.link, "")

    def test_inbox_page_and_mark_read(self):
        from notifications.services import notify

        note = notify(self.reader, title="Habari", link="/akaunti/", push=False)
        self.client.force_login(self.reader)
        self.assertContains(self.client.get(reverse("notifications_inbox")), "Habari")
        self.assertRedirects(self.client.get(reverse("notifications_open", args=[note.id])), "/akaunti/",
                             fetch_redirect_response=False)
        note.refresh_from_db()
        self.assertIsNotNone(note.read_at)
