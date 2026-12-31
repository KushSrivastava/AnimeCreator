"""Fast tests must not wait for a film that is being made right now, so they use a heavy slot of their own. Slow ones share the real one."""
import tempfile
from pathlib import Path

import pytest

from animecreator import jobs

REAL, OWN = jobs.LOCK, Path(tempfile.gettempdir()) / "animecreator-tests" / "heavy.lock"


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_setup(item):
    slow = any(item.get_closest_marker(name) for name in ("blender", "models", "e2e"))
    jobs.LOCK = REAL if slow else OWN
