"""Generate the OpenAPI for live routes without credentials or external requests."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from app.config import Settings
from app.main import create_app

if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        cfg = Settings(
            mode="live",
            db=folder + "/schema.db",
            token="unused",
            provider="unused",
            admin=1,
            wallet="0:" + "0" * 64,
            url="https://example.org",
            support="example",
            rate=1,
            uzs_rate=20000,
            overhead=1,
            max_nano=1,
            sales=False,
            pilot="",
        )
        app = create_app(cfg, market=object(), bot=object())
        schema = app.openapi()
        Path(__file__).with_name("openapi.json").write_text(
            json.dumps(schema, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
