import os
import tempfile
from pathlib import Path

# Isolated test database + storage, set before any app imports happen.
_tmp = Path(tempfile.mkdtemp(prefix="recallos-test-"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_tmp / 'test.db').as_posix()}"
os.environ["STORAGE_DIR"] = str(_tmp / "books")
os.environ["AI_PROVIDER_MODE"] = "mock"
os.environ["APP_ENV"] = "development"
