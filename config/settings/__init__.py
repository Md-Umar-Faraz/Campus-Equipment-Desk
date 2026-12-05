"""Select the explicit development or production settings module."""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parents[2]
requested_environment = os.environ.get("DJANGO_ENV", "").strip().lower()
if requested_environment != "production":
    load_dotenv(BASE_DIR / ".env", override=False)

DJANGO_ENV = os.environ.get("DJANGO_ENV", "production").strip().lower()
if DJANGO_ENV == "development":
    from .development import *  # noqa: F403
elif DJANGO_ENV == "production":
    from .production import *  # noqa: F403
else:
    raise RuntimeError("DJANGO_ENV must be either 'development' or 'production'.")
