"""Run the real engine against disposable metadata and synthetic payments."""
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
os.environ["SILENTLEAK_ENV"] = "development"
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
for key in list(os.environ):
    if key.startswith(("SILENTLEAK_", "FIREBASE_", "GROQ_", "SL_")) and key != "SILENTLEAK_ENV":
        os.environ.pop(key)

with TemporaryDirectory(prefix="silentleak-browser-") as folder:
    os.environ["SILENTLEAK_DATA_DIR"] = folder
    uvicorn.run("backend.ujjwal.main:app", host="127.0.0.1", port=8029, access_log=False)
