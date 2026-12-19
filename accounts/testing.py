"""Test helper: log a staff/admin account in the way the password step does."""
from core.utils import ADMIN_SESSION_KEY


def login_admin(client, user, password="Qissa-admin-test-1"):
    user.set_password(password)
    user.save(update_fields=["password"])
    client.force_login(user)
    session = client.session
    session[ADMIN_SESSION_KEY] = user.pk
    session.save()
