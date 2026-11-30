"""python -m app.export_openapi: refresh the committed API contract."""

import json
from pathlib import Path

from .main import app

if __name__ == "__main__":
    path = Path(__file__).parents[1] / "openapi.json"
    path.write_text(json.dumps(app.openapi(), indent=2) + "\n")
