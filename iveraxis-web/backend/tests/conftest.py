import os, tempfile

os.environ["DATABASE_URL"] = f"sqlite:///{tempfile.mkdtemp()}/t.db"
os.environ["MAX_ASSETS"] = "3"

import pytest
from fastapi.testclient import TestClient

from app import auth, mail
from app.db import Base, engine
from app.main import app
from tests.helpers import SENT


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    Base.metadata.drop_all(engine); Base.metadata.create_all(engine)
    SENT.clear()
    monkeypatch.setattr(mail, "send", lambda to, subject, html, link="": SENT.append(link))
    monkeypatch.setattr(mail, "send_detailed", lambda *args, **kwargs: {"sent": True})
    yield


@pytest.fixture
def c():
    return TestClient(app)
