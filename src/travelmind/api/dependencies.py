"""What every endpoint may need. Tests replace these."""

import uuid
from datetime import date, datetime, timedelta, timezone

from travelmind.config import LOCAL_USER

VIETNAM = timezone(timedelta(hours=7))


def get_user_id() -> uuid.UUID:
    return LOCAL_USER  # everything belongs to this user until login exists (T5.1)


def get_today() -> date:
    return datetime.now(VIETNAM).date()
