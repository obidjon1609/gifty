"""Ordinary test callers use the same host and request-ID rules as the JS client.
The negative security suite uses an unmodified FastAPI TestClient.
"""

import uuid

from fastapi.testclient import TestClient as ASGIClient


def fresh_id(request):
    if request.method == "POST":
        request.headers.setdefault("X-Request-ID", uuid.uuid4().hex)


class TestClient(ASGIClient):
    def __init__(self, app, **kwargs):
        cfg = app.state.store.cfg
        kwargs.setdefault(
            "base_url", cfg.url if cfg.mode == "live" else "http://127.0.0.1"
        )
        kwargs.setdefault("client", ("127.0.0.1", 41234))
        super().__init__(app, **kwargs)
        self.event_hooks["request"].append(fresh_id)
