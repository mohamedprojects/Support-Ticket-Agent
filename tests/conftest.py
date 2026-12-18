"""Some tests empty tables. They must never run against the online project."""

from urllib.parse import urlsplit

from worker.config import get_settings, use_online

if use_online() or urlsplit(get_settings().database_url).hostname not in ("127.0.0.1", "localhost"):
    raise SystemExit("The tests only run on the local database. Remove USE_ONLINE and check DATABASE_URL.")
