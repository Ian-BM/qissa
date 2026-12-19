# Qissa deployment notes

For the editorial visual identity release, see [BRAND_IDENTITY.md](BRAND_IDENTITY.md).
For where each feature lives in the code, see [CODE_GUIDE.md](CODE_GUIDE.md).

## Credits release (branch `credits-system`)

Premium plans and ClickPesa are replaced by manual, credit-based payments.

- **1 credit = 1 book = TZS 1,000** (`accounts/credits.py` → `CREDIT_PRICE_TZS`).
- Readers choose credits on `/nunua-credits/` (`/premium/` redirects there), pay
  by M-Pesa to 0621 932 919 and send a request. The admin approves it at
  `/dashboard/credits/`. Approval is idempotent; the balance always equals the
  ledger (`CreditTransaction`).
- Chapters 1–4 of every long story are free. From chapter 5, 1 credit unlocks
  the whole book for good (`StoryUnlock`). Short stories stay free.
- **Grandfathered Premium:** anyone whose Premium subscription is still running
  reads everything until it ends. No plans can be bought any more. The
  subscription code and `/dashboard/premium/` remain, hidden from the menu.
- Staff, `ADMIN_PHONES` and `EXCLUDED_READER_PHONES` (owner numbers) read free.
- In-app notifications at `/arifa/` with a bell in the header, plus Web Push
  pop-ups (PWA). Web push needs HTTPS (production has it). On iPhone it works
  only after the reader adds the site to the Home Screen; `/arifa/` says so.
- **Admin password:** readers still log in with a phone only. Admin accounts
  (staff and `ADMIN_PHONES`) must pass a password step at `/login/nenosiri/`.
  Without it no session is created and the dashboard stays closed. 5 wrong
  passwords per 15 minutes per IP and per number lock the step.
- ClickPesa is gone: the `payments` app, its pages, settings and the
  `recheck_payments` cron entry. Remove that cron line on the server if it exists.

### New environment variables (`.env`)

| Name | Purpose |
| --- | --- |
| `VAPID_PUBLIC_KEY` | Web Push public key. Empty = inbox only, no pop-ups. |
| `VAPID_PRIVATE_KEY` | Web Push private key. Keep secret. |
| `VAPID_SUBJECT` | Contact for push services, default `mailto:admin@getqissa.com`. |

`ADMIN_PHONES` and `EXCLUDED_READER_PHONES` are unchanged. `CLICKPESA_*` values
are no longer read and can be deleted. Admin passwords are **never** in `.env`.

### Migrations

All additive; nothing is deleted, renamed or rewritten:

- `accounts.0007_credits`: `User.credit_balance` (default 0), `CreditRequest`,
  `CreditTransaction`, `AdminLoginFailure`.
- `stories.0013_storyunlock`: `StoryUnlock` with a unique (user, story) rule.
- `notifications.0001_initial`: `Notification`, `PushSubscription`.

If production ever ran the uncommitted ClickPesa build, it may have the
migration records `accounts.0007_alter_premiumactivation_verified_by` and
`payments.0001_initial`. They are harmless leftovers (the new
`accounts.0007_credits` does not depend on them), but check with
`showmigrations` first, as below. Leave the `payments_paymentattempt` table in place.

### Deploy steps

Use the environment-aware **gunicorn-qissa** service. Keep the competing
`qissa.service` disabled; it omits `.env` and incorrectly selects SQLite.

1. Back up first: create a protected PostgreSQL custom-format backup with
   `pg_dump`, verify it with `pg_restore --list` and `pg_restore --file=/dev/null`,
   and note the current commit (`git rev-parse HEAD`) for rollback.

2. From `/home/django_deploy/qissa`, as `django_deploy`:

```sh
set -a; source .env; set +a
git fetch origin
git status --short                      # must be empty; stop if the server has local edits
git pull --ff-only origin main          # after credits-system is merged into main
venv/bin/pip install -r requirements.txt   # adds pywebpush
venv/bin/python manage.py check
venv/bin/python manage.py showmigrations accounts stories notifications
venv/bin/python manage.py migrate --plan
# Inspect the plan and confirm the backup before the next command.
venv/bin/python manage.py migrate --noinput
venv/bin/python manage.py collectstatic --noinput
```

3. Web Push keys, **once** (new keys later force every reader to switch pop-ups on again):

```sh
venv/bin/python manage.py generate_vapid_keys
```

   Paste the two printed lines into `.env` (add `VAPID_SUBJECT=` with your
   contact address if you want a different one).

4. Admin password for every admin number (asked twice, stored hashed):

```sh
venv/bin/python manage.py set_admin_password 0754938633
```

   Until this is done, that number cannot log in at all and the dashboard
   shows the same instruction. Existing admin sessions stop opening the
   dashboard after the deploy; log in again with the password.

5. As an administrator:

```sh
sudo systemctl restart gunicorn-qissa
sudo systemctl status gunicorn-qissa --no-pager -l
curl --fail --head https://getqissa.com/
curl --fail https://getqissa.com/nunua-credits/
curl --fail --head https://getqissa.com/sw.js
sudo journalctl -u gunicorn-qissa --since '5 minutes ago' --no-pager
```

6. Remove the old `recheck_payments` cron line if it is there (`crontab -e`).
   Do **not** run `reset_metrics` as part of this release.

7. Smoke test: log in as admin (phone, then password), open
   `/dashboard/credits/`; with a reader account send a 1-credit request, approve
   it, unlock a book, check the bell and `/arifa/`.

Check `/sw.js` reaches Django: nginx must not serve it as a static file. The
default site config only serves `/static/` and `/media/`, which is correct.

### Rollback

Return to the previous commit, `pip install -r requirements.txt`, and restart
`gunicorn-qissa`. Leave the new tables and columns in place; the old code
ignores them. Credits bought while the new code ran stay in the ledger. Do not
reverse migrations or restore an old database over new production data as a
routine rollback.

## Validation

The full suite passes locally: **62 tests** (Python 3.14 with the fixed template
context patch in `dashboard/apps.py`; production runs Python 3.12). New tests
cover: unlock charges exactly once, no negative balance, approval is idempotent,
ledger equals balance, admin login needs the password, readers cannot reach the
dashboard, grandfathered Premium still works, push failures keep the inbox
message and drop dead devices.

Checked in a browser on a copy of the local database: credits page (quick
buttons and total), request on the account page, locked screen, unlock (balance
5 → 4, chapters 5–6 open), inbox, light and dark mode, and 375px mobile width.
