import os
import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# Tests never touch real services or the developer's database.
os.environ["TUMI_MODE"] = "mock"
os.environ["TUMI_PBKDF2_ITERATIONS"] = "1000"  # fast hashing in tests only
os.environ.pop("TWILIO_ACCOUNT_SID", None)
os.environ.pop("TWILIO_AUTH_TOKEN", None)
os.environ.pop("GOOGLE_APPLICATION_CREDENTIALS", None)
os.environ.pop("RETELL_API_KEY", None)
os.environ.pop("TUMI_RETELL_DEFAULT_COMPANY", None)

TODAY = date(2026, 11, 20)  # a Friday


@pytest.fixture
def today() -> date:
    return TODAY
