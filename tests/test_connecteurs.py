"""Audio, webhooks WhatsApp / Turn.io / RapidPro, connecteur RapidPro, Programme Ambassadrices et Facebook."""
import base64
import hashlib
import hmac
import json
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from app.connecteurs import registre
from app.connecteurs.facebook_page import ConnecteurFacebookPage
from app.connecteurs.rapidpro import ConnecteurRapidPro
from app.db import SessionLocal
from app.models import Ambassadrice, Message
from app.pipeline.executeur import traiter_message
from app.pipeline.media import EtapeMedia
from app.routes import ambassadrices
from tests.conftest import ADMIN

FICHE = {"id_externe": "appel-1", "survenu_le": "2026-10-10T09:00:00", "langue": "fon", "zone": "Zou",
         "consentement": True, "duree_s": 312, "motif_declare": "cycle_effets_physiques", "issue_appel": "orientation",
         "id_conseillere": "conseillere-7"}


def messages(client):
    return client.get("/admin/messages", headers=ADMIN).json()


# ---------- Audio ----------

def test_audio_stocke_chiffre_et_ecoutable(client, creer_source):
    cle = {"X-API-Key": creer_source()["cle_api"]}
    son = b"ID3" + b"\x00" * 2000
    r = client.post("/v1/audio", headers=cle, data={"message": json.dumps(FICHE)}, files={"fichier": ("appel.mp3", son, "audio/mpeg")})
    assert r.json()["crees"] == 1, r.text
    [m] = messages(client)
    assert m["canal"] == "audio" and m["audio_disponible"] is True
    assert (m["duree_s"], m["motif_declare"], m["issue_appel"]) == (312, "cycle_effets_physiques", "orientation")
    assert m["statut"] == "en_attente"  # fon : attend l'API de langue

    with SessionLocal() as s:
        chemin = s.get(Message, m["id"]).audio_chemin
        assert s.get(Message, m["id"]).conseillere_hash and "conseillere-7" not in json.dumps(m)
    from app.stockage import _racine
    assert son not in (_racine() / chemin).read_bytes()  # chiffré sur le disque

    ecoute = client.get(f"/admin/messages/{m['id']}/audio", headers=ADMIN)
    assert ecoute.content == son and ecoute.headers["content-type"] == "audio/mpeg"


def test_audio_refus_doublon_et_format(client, creer_source):
    cle = {"X-API-Key": creer_source()["cle_api"]}
    envoi = lambda fiche, nom="a.mp3": client.post("/v1/audio", headers=cle, data={"message": json.dumps(fiche)},
                                                   files={"fichier": (nom, b"ID3...", "audio/mpeg")})
    assert envoi({**FICHE, "consentement": False}).json()["refuses_consentement"] == 1
    assert envoi(FICHE).json()["crees"] == 1
    from app.stockage import _racine
    fichiers_avant = len(list(_racine().iterdir()))
    assert envoi(FICHE).json()["doublons"] == 1
    assert len(list(_racine().iterdir())) == fichiers_avant  # pas de fichier orphelin
    assert envoi({**FICHE, "id_externe": "x"}, nom="virus.exe").status_code == 400
    faux = client.post("/v1/audio", headers=cle, data={"message": json.dumps({**FICHE, "id_externe": "y"})},
                       files={"fichier": ("appel.mp3", bytes.fromhex("4d5a9000") + b" executable", "audio/mpeg")})
    assert faux.status_code == 400 and "pas un enregistrement audio" in faux.json()["detail"]


# ---------- Webhooks ----------

def payload_meta(*messages_):
    return {"object": "whatsapp_business_account", "entry": [{"id": "1", "changes": [{"field": "messages", "value": {
        "messaging_product": "whatsapp", "contacts": [{"profile": {"name": "Awa"}, "wa_id": "22997000000"}],
        "messages": list(messages_)}}]}]}


TEXTE_WA = {"from": "22997000000", "id": "wamid.1", "timestamp": "1790000000", "type": "text",
            "text": {"body": "Est-ce que l'implant fait saigner ?"}}
AUDIO_WA = {"from": "22997000000", "id": "wamid.2", "timestamp": "1790000100", "type": "audio",
            "audio": {"id": "media-42", "mime_type": "audio/ogg; codecs=opus", "voice": True}}


def test_webhook_meta_verification_et_signature(client, creer_source):
    config = {"meta_verify_token": "mon-jeton", "meta_app_secret": "secret-app", "valeurs_par_defaut": {"consentement": True, "langue": "fr"}}
    cle = creer_source("WhatsApp", type="chatbot", config=config)["cle_api"]

    defi = client.get("/v1/webhooks/meta", params={"cle": cle, "hub.mode": "subscribe", "hub.verify_token": "mon-jeton", "hub.challenge": "1234"})
    assert defi.status_code == 200 and defi.text == "1234"
    assert client.get("/v1/webhooks/meta", params={"cle": cle, "hub.mode": "subscribe", "hub.verify_token": "faux", "hub.challenge": "1"}).status_code == 403

    corps = json.dumps(payload_meta(TEXTE_WA, {"id": "x", "type": "sticker"})).encode()
    assert client.post(f"/v1/webhooks/meta?cle={cle}", content=corps, headers={"X-Hub-Signature-256": "sha256=faux"}).status_code == 401
    signature = "sha256=" + hmac.new(b"secret-app", corps, hashlib.sha256).hexdigest()
    r = client.post(f"/v1/webhooks/meta?cle={cle}", content=corps, headers={"X-Hub-Signature-256": signature})
    assert r.json()["crees"] == 1  # l'autocollant est ignoré
    [m] = messages(client)
    assert m["contenu"] == "Est-ce que l'implant fait saigner ?" and m["categorie"] == "cycle_effets_physiques"
    assert "22997000000" not in json.dumps(m) and "Awa" not in json.dumps(m)

    # Accusé de lecture (pas de messages) : accepté, rien d'enregistré
    statut = json.dumps({"entry": [{"changes": [{"value": {"statuses": [{"id": "wamid.1"}]}}]}]}).encode()
    signature = "sha256=" + hmac.new(b"secret-app", statut, hashlib.sha256).hexdigest()
    assert client.post(f"/v1/webhooks/meta?cle={cle}", content=statut, headers={"X-Hub-Signature-256": signature}).json()["crees"] == 0


def test_note_vocale_whatsapp_telechargee(client, creer_source, monkeypatch):
    config = {"meta_access_token": "jeton-wa", "valeurs_par_defaut": {"consentement": True}}
    cle = creer_source("WhatsApp vocal", type="chatbot", config=config)["cle_api"]

    def graph(requete: httpx.Request):
        assert requete.headers["authorization"] == "Bearer jeton-wa"
        if requete.url.path.endswith("/media-42"):
            return httpx.Response(200, json={"url": "https://lookaside.fbsbx.com/fichier"})
        return httpx.Response(200, content=b"OggS-voix", headers={"content-type": "audio/ogg"})

    from app.pipeline import executeur
    monkeypatch.setattr(executeur, "EtapeMedia", lambda: EtapeMedia(client=httpx.Client(transport=httpx.MockTransport(graph))))
    client.post(f"/v1/webhooks/meta?cle={cle}", json=payload_meta(AUDIO_WA))
    [m] = messages(client)
    assert m["canal"] == "audio" and m["audio_disponible"] is True
    assert client.get(f"/admin/messages/{m['id']}/audio", headers=ADMIN).content == b"OggS-voix"


def test_note_vocale_sans_jeton_reste_en_attente(client, creer_source):
    cle = creer_source("WA sans jeton", type="chatbot", config={"valeurs_par_defaut": {"consentement": True}})["cle_api"]
    client.post("/v1/webhooks/meta", headers={"X-API-Key": cle}, json=payload_meta(AUDIO_WA))
    [m] = messages(client)
    assert m["statut"] == "en_attente" and m["erreur"].startswith("media")


def test_webhook_turn_et_rapidpro(client, creer_source):
    config = {"turn_secret": "secret-turn", "valeurs_par_defaut": {"consentement": True, "langue": "fr"}}
    cle_turn = creer_source("Turn", type="chatbot", config=config)["cle_api"]
    corps = json.dumps({"messages": [TEXTE_WA], "contacts": []}).encode()
    signature = base64.b64encode(hmac.new(b"secret-turn", corps, hashlib.sha256).digest()).decode()
    assert client.post("/v1/webhooks/turn", headers={"X-API-Key": cle_turn, "X-Turn-Hook-Signature": "faux"}, content=corps).status_code == 401
    assert client.post("/v1/webhooks/turn", headers={"X-API-Key": cle_turn, "X-Turn-Hook-Signature": signature}, content=corps).json()["crees"] == 1

    cle_rp = creer_source("RapidPro", type="chatbot", config={"valeurs_par_defaut": {"consentement": True, "langue": "fr"}})["cle_api"]
    flux = {"contact": {"uuid": "c-1", "name": "Awa"}, "flow": {"name": "PF"}, "run": {"uuid": "r-1", "created_on": "2026-10-01T10:00:00Z"},
            "path": [{}, {}], "input": {"text": "Où trouver la pilule ?", "created_on": "2026-10-01T10:01:00Z"}}
    assert client.post("/v1/webhooks/rapidpro", headers={"X-API-Key": cle_rp}, json=flux).json()["crees"] == 1
    assert client.post("/v1/webhooks/inconnu", headers={"X-API-Key": cle_rp}, json={}).status_code == 404
    assert {m["categorie"] for m in messages(client)} == {"cycle_effets_physiques", "choix_changement_arret"}


def test_connecteur_rapidpro_pagination(client, creer_source, monkeypatch):
    pages = {
        None: {"results": [{"id": 1, "direction": "in", "text": "Je veux arrêter l'injectable", "created_on": "2026-10-01T08:00:00Z", "contact": {"uuid": "c1"}},
                           {"id": 2, "direction": "out", "text": "Réponse du bot", "created_on": "2026-10-01T08:00:05Z"}],
               "next": "https://textit.test/api/v2/messages.json?cursor=abc"},
        "abc": {"results": [{"id": 3, "direction": "in", "text": "Mes règles sont en retard", "created_on": "2026-10-02T08:00:00Z"}], "next": None},
    }

    def api(requete: httpx.Request):
        assert requete.headers["authorization"] == "Token tok"
        return httpx.Response(200, json=pages[requete.url.params.get("cursor")])

    mock = httpx.Client(transport=httpx.MockTransport(api))
    monkeypatch.setitem(registre.CONNECTEURS, "rapidpro", lambda source: ConnecteurRapidPro(source, client=mock))
    config = {"connecteur": "rapidpro", "url": "https://textit.test", "jeton": "tok", "valeurs_par_defaut": {"consentement": True, "langue": "fr"}}
    source = creer_source("TextIt", mode="pull", type="chatbot", config=config)
    r = client.post(f"/admin/sources/{source['id']}/synchroniser", headers=ADMIN).json()
    assert r["crees"] == 2  # le message sortant du bot est ignoré
    assert client.get(f"/admin/sources/{source['id']}", headers=ADMIN).json()["curseur_synchro"] == "2026-10-02T08:00:00Z"


# ---------- Ambassadrices ----------

@pytest.fixture
def ambassadrice(client):
    r = client.post("/admin/ambassadrices", headers=ADMIN, json={"nom_usage": "Awa", "organisation": "Réseau féministe"})
    assert r.status_code == 201, r.text
    jeton = r.json()["lien"].split("/ambassadrice/")[1]
    return r.json()["id"], jeton


def test_ambassadrice_consentement_don_et_retrait(client, ambassadrice):
    id_, jeton = ambassadrice
    espace = client.get(f"/ambassadrices/{jeton}").json()
    assert espace["statut"] == "invitee" and espace["facebook_disponible"] is False
    assert client.get("/ambassadrices/jeton-bidon").status_code == 404

    elements = [
        {"texte": "On dit que le stérilet rend stérile, c'est vrai ?", "date": "2026-09-01T10:00:00Z", "type": "commentaire"},
        {"texte": "pilule effets secondaires", "date": "2026-09-02T10:00:00Z", "type": "recherche"},
        {"texte": "Photos de la fête de famille", "date": "2026-09-03T10:00:00Z", "type": "publication"},
    ]
    assert client.post(f"/ambassadrices/{jeton}/don", json={"elements": elements}).status_code == 403  # pas encore consenti

    assert client.post(f"/ambassadrices/{jeton}/consentement", json={"accepte": True, "version": "0.9"}).status_code == 409
    assert client.post(f"/ambassadrices/{jeton}/consentement", json={"accepte": True, "version": "1.0"}).json()["statut"] == "active"

    r = client.post(f"/ambassadrices/{jeton}/don", json={"elements": elements}).json()
    assert r["crees"] == 2 and "1 élément(s) hors sujet" in r["erreurs"][0]["detail"]
    assert client.post(f"/ambassadrices/{jeton}/don", json={"elements": elements}).json()["doublons"] == 2
    textes = {m["contenu"] for m in messages(client)}
    assert "Photos de la fête de famille" not in textes and len(textes) == 2

    [resume] = client.get("/admin/ambassadrices", headers=ADMIN).json()
    assert (resume["statut"], resume["elements_donnes"]) == ("active", 2)

    assert client.delete(f"/ambassadrices/{jeton}").json()["messages_supprimes"] == 2
    assert messages(client) == []
    assert client.get(f"/ambassadrices/{jeton}").status_code == 404  # le lien ne fonctionne plus


def test_connexion_facebook_et_lecture_page(client, ambassadrice, monkeypatch):
    id_, jeton = ambassadrice
    client.post(f"/ambassadrices/{jeton}/consentement", json={"accepte": True, "version": "1.0"})
    assert client.get(f"/ambassadrices/{jeton}/facebook").status_code == 503  # application Meta pas configurée

    from app.config import parametres
    monkeypatch.setattr(ambassadrices, "parametres", type(parametres)(**{**parametres.__dict__, "meta_app_id": "app", "meta_app_secret": "sec"}))
    url = client.get(f"/ambassadrices/{jeton}/facebook").json()["url"]
    params = parse_qs(urlparse(url).query)
    assert params["scope"] == [ambassadrices.PERMISSIONS_FACEBOOK] and jeton not in url  # l'état est chiffré

    def graph(requete: httpx.Request):
        if requete.url.path.endswith("/oauth/access_token"):
            return httpx.Response(200, json={"access_token": "longue" if "fb_exchange_token" in requete.url.params else "courte"})
        if requete.url.path.endswith("/me/accounts"):
            assert requete.url.params["access_token"] == "longue"
            return httpx.Response(200, json={"data": [{"id": "p1", "name": "Parlons PF", "access_token": "jeton-page"}]})
        raise AssertionError(requete.url)

    with SessionLocal() as s:
        amb = s.get(Ambassadrice, id_)
        assert ambassadrices.connecter_pages(s, amb, "code", httpx.Client(transport=httpx.MockTransport(graph))) == 1

    [page] = client.get("/admin/ambassadrices", headers=ADMIN).json()[0]["pages"]
    source = client.get(f"/admin/sources/{page['id']}", headers=ADMIN).json()
    assert "jeton-page" not in json.dumps(source)  # jeton chiffré en base

    def feed(requete: httpx.Request):
        assert requete.url.params["access_token"] == "jeton-page"
        return httpx.Response(200, json={"data": [{"id": "post1", "comments": {"data": [
            {"id": "c1", "message": "L'implant m'a fait grossir, c'est normal ?", "created_time": "2026-10-20T10:00:00+0000", "from": {"id": "u1", "name": "Fifi"}},
            {"id": "c2", "message": "Bravo pour la photo !", "created_time": "2026-10-20T11:00:00+0000"},
        ]}}]})

    monkeypatch.setitem(registre.CONNECTEURS, "facebook_page",
                        lambda s: ConnecteurFacebookPage(s, client=httpx.Client(transport=httpx.MockTransport(feed))))
    assert client.post(f"/admin/sources/{page['id']}/synchroniser", headers=ADMIN).json()["crees"] == 1
    [m] = messages(client)
    assert m["contenu"] == "L'implant m'a fait grossir, c'est normal ?" and "Fifi" not in json.dumps(m)

    client.delete(f"/admin/ambassadrices/{id_}", headers=ADMIN)
    assert messages(client) == [] and client.get(f"/admin/sources/{page['id']}", headers=ADMIN).status_code == 404


def test_traitement_media_ignore_message_texte():
    message = Message(id=1, canal="texte", contenu="J'ai mes règles", langue="fr", extra={})
    traiter_message(message, [EtapeMedia()])
    assert message.statut == "traite"
