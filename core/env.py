"""Load settings from a local `.env` file.

Why this exists
---------------
Secrets (the Django secret key, database password)
must never be written into the code. They live in a file called `.env` in the
project folder, which Git ignores.

On the production server the service already loads `.env`. This helper makes
the same file work on your own computer when you run `python manage.py ...`.

Rules
-----
* One setting per line:  NAME=value
* Lines starting with # are comments.
* A value already set in the real environment always wins over the file.
"""
import os
from pathlib import Path


def load_env_file(path: Path) -> None:
    """Read NAME=value lines from `path` into os.environ (if the file exists)."""
    if not path.is_file():
        return

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue

        name, value = line.split("=", 1)
        name = name.strip()
        value = value.strip().strip('"').strip("'")

        # setdefault: never override something the server already configured.
        os.environ.setdefault(name, value)
