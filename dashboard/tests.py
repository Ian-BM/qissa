from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from accounts.testing import login_admin


class ChangePasswordTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user("0700000001", "Admin")
        self.admin.is_staff = True
        self.admin.save()
        login_admin(self.client, self.admin)
        self.url = reverse("admin_change_password")

    def post(self, old, new, new2=None):
        return self.client.post(self.url, {"old_password": old, "new_password": new, "new_password2": new2 or new})

    def test_change_keeps_admin_logged_in(self):
        self.post("Qissa-admin-test-1", "Mpya-salama-2026")
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.check_password("Mpya-salama-2026"))
        self.assertEqual(self.client.get(self.url).status_code, 200)

    def test_wrong_old_or_mismatch_changes_nothing(self):
        self.post("wrong", "Mpya-salama-2026")
        self.post("Qissa-admin-test-1", "Mpya-salama-2026", "Tofauti-2026")
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.check_password("Qissa-admin-test-1"))

    def test_reader_cannot_open(self):
        self.client.force_login(User.objects.create_user("0700000002", "Msomaji"))
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_four_digit_pin_allowed(self):
        self.post("Qissa-admin-test-1", "1122")
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.check_password("1122"))
