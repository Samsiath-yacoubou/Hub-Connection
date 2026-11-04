import os
import tempfile

# Base de test isolée, configurée avant l'import de l'application.
_dossier = tempfile.mkdtemp()
os.environ["HUB_DATABASE_URL"] = f"sqlite:///{_dossier}/test.db"
os.environ["HUB_ADMIN_TOKEN"] = "jeton-test"
os.environ["HUB_SYNCHRO_AUTO"] = "false"
os.environ["HUB_STOCKAGE_DIR"] = f"{_dossier}/stockage"
# Valeurs vides (et non absentes) pour que le fichier .env local ne les remplisse pas.
os.environ["HUB_LANGUE_API_URL"] = ""
os.environ["HUB_LANGUE_API_CLE"] = "cle-test"
os.environ["HUB_LANGUE_API_TYPE"] = "generique"
os.environ["HUB_CLASSIFICATION_API_URL"] = ""
os.environ["META_APP_ID"] = ""
os.environ["META_APP_SECRET"] = ""

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.db import Base, engine  # noqa: E402
from app.main import app  # noqa: E402

ADMIN = {"Authorization": "Bearer jeton-test"}


@pytest.fixture
def client():
    Base.metadata.drop_all(engine)
    with TestClient(app) as c:
        yield c


@pytest.fixture
def creer_source(client):
    def _creer(nom="Ligne Verte Test", mode="push", type="ligne_verte", config=None):
        r = client.post("/admin/sources", headers=ADMIN, json={"nom": nom, "type": type, "mode": mode, "config": config or {}})
        assert r.status_code == 201, r.text
        return r.json()

    return _creer
