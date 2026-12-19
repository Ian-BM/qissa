# Qissa code guide

A plain-language map of the site: what each feature is and which file to open
when you want to change it. Qissa is a Django project; each folder below is one
"app" (one area of the site).

## Where things live

| Folder | What it is |
| --- | --- |
| `core/` | Project settings and the top-level address book (`urls.py`). |
| `accounts/` | Reader accounts (phone-number login), admin password step, credits. |
| `pages/` | Homepage, long-story list and the Nunua Credits page. |
| `stories/` | Long stories, chapters, locks, likes, view counting. |
| `shorts/` | Short stories, their views and likes. |
| `notifications/` | The /arifa/ inbox, the bell, Web Push pop-ups and the service worker. |
| `dashboard/` | The Studio at `/dashboard/` (admins only). |
| `templates/` | The HTML of every page, grouped by app. |
| `static/` | CSS, JavaScript and brand images. |

Inside an app the files always play the same roles:

- `models.py`: the database tables.
- `views.py`: what happens when a page is opened or a form is sent.
- `urls.py`: which web address opens which view.
- `services.py` / `credits.py` / `subscriptions.py`: the business rules, kept out of views.
- `tests.py`: automatic checks. Run all of them with `python manage.py test`.
- `management/commands/`: commands you run as `python manage.py <name>`.

## "I want to change…"

| I want to… | Open |
| --- | --- |
| Change the price of a credit (TZS) | `accounts/credits.py` → `CREDIT_PRICE_TZS` |
| Change the M-Pesa number readers pay to | `accounts/credits.py` → `PAYMENT_NUMBER` (and the number shown in `templates/payment/buy_credits.html`) |
| Change how many pending requests a reader may have | `accounts/credits.py` → `MAX_PENDING_REQUESTS` |
| Change how many chapters are free | `stories/locking.py` → `FREE_CHAPTER_LIMIT` |
| Change who can read a locked chapter | `stories/locking.py` (the only place) |
| Change the Nunua Credits page | `templates/payment/buy_credits.html`, `pages/views.py` → `buy_credits` |
| Change the locked screen | `templates/payment/paywall.html`, `templates/partials/unlock_button.html` |
| Change what the credits dashboard shows | `dashboard/views.py` → `credits_overview`, `templates/dash/credits.html` |
| Change notification texts | `accounts/credits.py` (credits messages), `templates/notifications/inbox.html` |
| Change who is left out of view counts / reads free | `.env` → `EXCLUDED_READER_PHONES` |
| Change who can open the dashboard | `.env` → `ADMIN_PHONES`, then `set_admin_password` for each number |
| Change the failed-password limit | `accounts/views.py` → `ADMIN_MAX_FAILURES`, `ADMIN_FAILURE_WINDOW` |
| Change homepage filters / genres | `pages/views.py` → `GENRE_SLUGS`, `templates/pages/home.html` |
| Change short-story categories | `shorts/models.py` → `CATEGORY_CHOICES` |
| Change the header, footer or menu | `templates/base.html` |
| Change dashboard numbers and charts | `dashboard/analytics.py` |

## Features, one by one

### Accounts (`accounts/`)
Readers register and log in with a phone number only. `accounts/phone.py`
checks numbers. The reader's own page is `/akaunti/` (`dashboard_view`): credit
balance, their credit requests and the books they unlocked.

### Admin login (`accounts/views.py`, `core/utils.py`)
Admin accounts (staff, or a number in `ADMIN_PHONES`) never get a session from
the phone alone. After the phone, `/login/nenosiri/` asks for the password set
with `python manage.py set_admin_password <number>`. Only that step puts the
`admin_password_ok` marker in the session, and `@admin_required` checks it on
every dashboard view, so no other login or old session opens the dashboard.
An admin number without a password is refused with a message to run the
command. Wrong passwords are counted in `AdminLoginFailure`: 5 per 15 minutes
per IP and per number. Admin numbers cannot be registered from the sign-up page.

### Credits (`accounts/credits.py`)
1 credit = 1 book = TZS 1,000. `accounts/credits.py` is the only code that
changes `User.credit_balance`; every change also writes a `CreditTransaction`
row (PURCHASE_APPROVED, STORY_UNLOCK or ADMIN_ADJUST) in the same transaction,
with `select_for_update` on the reader's row. The balance can never go below
zero. `ledger_mismatches()` lists any reader whose balance is not the sum of
their ledger; it should always return an empty list.

1. The reader picks a number of credits on `/nunua-credits/`, pays by M-Pesa to
   0621 932 919 and sends a `CreditRequest` (credits, amount, sender name or
   reference, their login phone). It is PENDING. At most 3 pending per reader.
2. The admin gets an inbox notification and opens `/dashboard/credits/`.
3. **Kubali** (the credits can be changed to what was really paid) adds the
   credits once: a second click or a refresh finds the request no longer
   PENDING and does nothing. **Kataa** closes it with an optional reason.
4. **Weka credits** gives (or with a minus number removes) credits to any phone.

### Unlocking books (`stories/locking.py`)
Chapters 1–4 of every long story are free; chapter 5 and later are locked.
`unlock_story` spends 1 credit and creates a `StoryUnlock` (unique per reader
and story), which opens every chapter of that book, now and later. Readers with
an old Premium subscription that has not run out, staff, admins and the owner
numbers read everything free. The old per-chapter `is_locked` flag no longer
decides anything; the dashboard shows the lock from the chapter number.

### Old Premium plans (`accounts/subscriptions.py`)
No longer sold: `/premium/` redirects to `/nunua-credits/` and the dashboard
menu no longer shows Premium. Readers whose subscription is still running keep
full access until it ends. The code and `/dashboard/premium/` stay for now.

### Notifications (`notifications/`)
`notify()` always saves a `Notification` (the `/arifa/` inbox and the bell in
the header) and then, after the database commit, sends a Web Push pop-up to
each of the reader's devices (`PushSubscription`). Devices that answer 404/410
are deleted. If push fails or no VAPID keys are set, the inbox still has the
message. Readers switch pop-ups on with the **Washa arifa** button on `/arifa/`
(never on page load). On iPhone this only works after "Add to Home Screen".
The service worker is `static/js/sw.js`, served at `/sw.js`. Broadcasts:
`/dashboard/arifa/`.

### Stories and chapters (`stories/`)
A `Story` has `Chapter`s. `stories/reader_stats.py` counts views; the owner's
and staff's own reading is never counted.

### Short stories (`shorts/`)
Free 2–3 minute reads. Each reader or visitor counts as one view per story.

### Studio dashboard (`dashboard/`)
Analytics (Revenue = TZS from approved credit purchases), stories and chapters,
short stories, **Credits**, **Arifa** (broadcast), monetization, drafts,
performance and manual access.

## Commands

| Command | What it does |
| --- | --- |
| `python manage.py runserver` | Run the site on your computer at http://127.0.0.1:8000 |
| `python manage.py migrate` | Apply database changes after pulling new code |
| `python manage.py test` | Run all automatic checks |
| `python manage.py reset_metrics` | Set all public view counts back to zero |
| `python manage.py set_admin_password 0754938633` | Set or change an admin number's password (asks twice) |
| `python manage.py generate_vapid_keys` | Print new Web Push keys for `.env` (once) |
| `python manage.py expire_subscriptions` | Switch off Premium that has run out |

## Secrets

Secrets live in `.env` (copy `.env.example`). Never paste keys into code,
chats or Git. `core/env.py` loads the file; `core/settings.py` reads the values.
