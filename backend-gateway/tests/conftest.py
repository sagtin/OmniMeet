"""Keeps tests away from the developer's real database, keys and LiveKit server."""

import os
import tempfile
from pathlib import Path

# Set before any test imports the gateway, because its modules read these at import time.
# Values already present in the environment also win over a local .env file.
_temp_dir = tempfile.TemporaryDirectory(prefix="omnimeet-tests-", ignore_cleanup_errors=True)
os.environ["SQLITE_DB_PATH"] = str(Path(_temp_dir.name) / "test.db")
for name in ("GEMINI_API_KEY", "LIVEKIT_URL", "LIVEKIT_API_KEY", "LIVEKIT_API_SECRET"):
    os.environ[name] = ""
