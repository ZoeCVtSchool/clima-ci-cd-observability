import os
import secrets

os.environ.setdefault("APP_SESSION_SECRET", secrets.token_urlsafe(48))
os.environ.setdefault("SESSION_COOKIE_SECURE", "false")
