import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def pytest_configure(config):
    import tempfile
    tmp = tempfile.mkdtemp()
    os.environ["DATABASE_URL"] = f"sqlite:///{tmp}/test.db"
    os.environ["CONTENT_DIR"] = f"{tmp}/Content"
    os.environ["AGENT_MODE"] = "offline"
    os.environ["DASHBOARD_ADMIN_TOKEN"] = "test-token"
    for k in ("META_PAGE_ACCESS_TOKEN", "META_IG_USER_ID"):
        os.environ.pop(k, None)
