"""Set (or change) the password an admin number needs to log in.

Run on the server:  python manage.py set_admin_password 0754938633
You are asked for the password twice; it is stored hashed (Django's standard
hasher) and never written to `.env` or the code. The number must be in
ADMIN_PHONES or belong to a staff account. Changing it logs that admin out
everywhere.
"""
import getpass

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError

from accounts.models import User
from accounts.phone import PhoneValidationError, phone_lookup_variants
from core.utils import is_admin_phone


class Command(BaseCommand):
    help = "Set the password for an admin phone number (asks for it twice)."

    def add_arguments(self, parser):
        parser.add_argument("phone")

    def handle(self, *args, phone, **options):
        try:
            variants = phone_lookup_variants(phone)
        except PhoneValidationError as exc:
            raise CommandError(str(exc)) from exc

        user = User.objects.filter(phone__in=variants).first()
        if not is_admin_phone(phone) and not (user and user.is_staff):
            raise CommandError("This number is not in ADMIN_PHONES and is not a staff account.")
        if not user:
            user = User.objects.create_user(phone=phone, name="Admin")
            self.stdout.write(f"Created account {user.phone}.")

        password = getpass.getpass("New password: ")
        if password != getpass.getpass("Repeat password: "):
            raise CommandError("The passwords do not match.")
        try:
            validate_password(password, user)
        except ValidationError as exc:
            raise CommandError(" ".join(exc.messages)) from exc

        user.set_password(password)
        user.save(update_fields=["password"])
        self.stdout.write(self.style.SUCCESS(f"Password set for {user.phone}."))
