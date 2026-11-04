"""Appels en temps réel : découpage de la parole, traduction en direct, enregistrement final."""
import asyncio
import base64
import json
import math
import struct
import time
import uuid

import httpx
import pytest

from app.appels import audiosocket, moteur
from app.appels.audio import mulaw_vers_pcm16, rms
from app.config import parametres
from tests.conftest import ADMIN

FREQ = 8000
TRAME = 160  # 20 ms à 8 kHz


def parole(secondes: float) -> bytes:
    n = int(FREQ * secondes)
    return b"".join(struct.pack("<h", int(8000 * math.sin(2 * math.pi * 440 * i / FREQ))) for i in range(n))


def silence(secondes: float) -> bytes:
    return b"\x00\x00" * int(FREQ * secondes)


def trames(pcm: bytes):
    for i in range(0, len(pcm), TRAME * 2):
        yield pcm[i:i + TRAME * 2]


TRADUCTIONS = {"appelante": ["J'ai des saignements avec l'implant", "depuis trois semaines, c'est normal ?"],
               "conseillere": ["Bonjour madame, je vous écoute"]}


@pytest.fixture
def api_langue(monkeypatch):
    """API de langue simulée + appels remis à zéro."""
    recus = []

    def repondre(requete: httpx.Request):
        corps = requete.content.decode("latin-1")
        piste = "conseillere" if 'name="piste"\r\n\r\nconseillere' in corps else "appelante"
        assert 'name="fichier"' in corps and "RIFF" in corps  # un vrai fichier WAV est envoyé
        recus.append(piste)
        n = sum(1 for p in recus if p == piste) - 1
        return httpx.Response(200, json={"langue": "fon", "transcription": f"[fon {piste} {n}]",
                                         "traduction": TRADUCTIONS[piste][n % len(TRADUCTIONS[piste])]})

    monkeypatch.setattr(moteur, "parametres", type(parametres)(**{**parametres.__dict__, "langue_api_url": "https://langue.test/traiter"}))
    monkeypatch.setattr(moteur, "creer_client_langue", lambda: httpx.AsyncClient(transport=httpx.MockTransport(repondre)))
    moteur.gestionnaire.__init__()
    yield recus
    moteur.gestionnaire.__init__()


@pytest.fixture
def sans_api():
    moteur.gestionnaire.__init__()
    yield
    moteur.gestionnaire.__init__()


def lire_jusqua_fin(ws) -> list[dict]:
    evenements = []
    while True:
        e = ws.receive_json()
        evenements.append(e)
        if e["type"] in ("fin", "erreur"):
            return evenements


def test_audio_outils():
    assert rms(silence(0.1)) == 0 and rms(parole(0.1)) > 5000
    assert len(mulaw_vers_pcm16(b"\xff\x00\x80")) == 6
    assert struct.unpack("<3h", mulaw_vers_pcm16(b"\xff\x00\x80")) == (0, -32124, 32124)


def test_appel_en_direct_traduit_et_enregistre(client, creer_source, api_langue):
    cle = creer_source("Ligne verte direct")["cle_api"]
    son = parole(2) + silence(1) + parole(2) + silence(1)
    with client.websocket_connect("/v1/appels/flux") as ws:
        ws.send_json({"type": "debut", "cle": cle, "id_appel": "LV-778", "consentement": True,
                      "format": {"encodage": "pcm16", "frequence": FREQ}, "appelant": "+22997000000", "zone": "Borgou"})
        assert ws.receive_json()["type"] == "accepte"
        for t in trames(son):
            ws.send_bytes(t)
        ws.send_json({"type": "fin"})
        evenements = lire_jusqua_fin(ws)

    traduits = [e for e in evenements if e["type"] == "segment" and e["etat"] == "traduit"]
    assert [s["traduction"] for s in sorted(traduits, key=lambda s: s["sequence"])] == TRADUCTIONS["appelante"]
    assert all(1.5 <= s["fin_s"] - s["debut_s"] <= 3.5 for s in traduits)  # coupé sur les silences
    fin = evenements[-1]
    assert fin["type"] == "fin" and fin["categorie"] == "cycle_effets_physiques"

    [m] = client.get("/admin/messages", headers=ADMIN).json()
    assert m["id"] == fin["message_id"] and m["id_externe"] == "LV-778"
    assert m["texte_fr"] == "J'ai des saignements avec l'implant depuis trois semaines, c'est normal ?"
    assert (m["langue"], m["zone"], m["duree_s"], m["statut"], m["audio_disponible"]) == ("fon", "Borgou", 6, "traite", True)
    assert "+22997000000" not in json.dumps(m)
    assert client.get(f"/admin/messages/{m['id']}/audio", headers=ADMIN).content[:4] == b"RIFF"


def test_twilio_deux_voix_seule_l_appelante_est_conservee(client, creer_source, api_langue):
    cle = creer_source("Ligne verte Twilio")["cle_api"]
    voix, blanc = (b"\x00\x80" * 80), (b"\xff" * 160)  # µ-law : son fort / silence
    with client.websocket_connect("/v1/appels/twilio") as ws:
        ws.send_json({"event": "connected"})
        ws.send_json({"event": "start", "start": {"callSid": "CA123", "mediaFormat": {"encoding": "audio/x-mulaw", "sampleRate": 8000},
                                                    "customParameters": {"cle": cle, "consentement": "true"}}})
        sequence = [("outbound", voix)] * 100 + [("outbound", blanc)] * 50 + [("inbound", voix)] * 100 + [("inbound", blanc)] * 50
        for piste, donnees in sequence:
            ws.send_json({"event": "media", "media": {"track": piste, "payload": base64.b64encode(donnees).decode()}})
        ws.send_json({"event": "stop"})

    # Twilio n'attend pas de réponse : on laisse au hub le temps de finir l'enregistrement
    for _ in range(100):
        if moteur.gestionnaire.recents and moteur.gestionnaire.recents[0].etat == "termine":
            break
        time.sleep(0.05)
    [appel] = client.get("/admin/appels", headers=ADMIN).json()["appels"]
    assert {s["piste"] for s in appel["segments"]} == {"appelante", "conseillere"}
    [m] = client.get("/admin/messages", headers=ADMIN).json()
    assert m["id_externe"] == "CA123" and m["texte_fr"] == "J'ai des saignements avec l'implant"  # la conseillère n'est pas stockée


def test_appel_refuse_sans_consentement_ou_sans_cle(client, creer_source, sans_api):
    cle = creer_source("Ligne verte refus")["cle_api"]
    for debut, attendu in [({"type": "debut", "cle": cle, "consentement": False}, "consentement"),
                           ({"type": "debut", "cle": "faux", "consentement": True}, "Clé API"),
                           ({"type": "autre"}, "Premier message")]:
        with client.websocket_connect("/v1/appels/flux") as ws:
            ws.send_json(debut)
            reponse = ws.receive_json()
            assert reponse["type"] == "erreur" and attendu in reponse["detail"]
    assert client.get("/admin/messages", headers=ADMIN).json() == []


def test_api_de_langue_non_branchee_appel_conserve_en_attente(client, creer_source, sans_api):
    cle = creer_source("Ligne verte sans API")["cle_api"]
    with client.websocket_connect(f"/v1/appels/flux?cle={cle}") as ws:
        ws.send_json({"type": "debut", "consentement": True, "langue": "fon"})
        ws.receive_json()
        for t in trames(parole(2) + silence(1)):
            ws.send_bytes(t)
        ws.send_json({"type": "fin"})
        evenements = lire_jusqua_fin(ws)
    assert any(e.get("etat") == "en_attente" for e in evenements)
    [m] = client.get("/admin/messages", headers=ADMIN).json()
    assert m["statut"] == "en_attente" and m["audio_disponible"]  # retraité plus tard avec l'appel complet


def test_ecran_en_direct(client, creer_source, api_langue):
    cle = creer_source("Ligne verte écran")["cle_api"]
    with client.websocket_connect("/admin/appels/direct") as ecran:
        ecran.send_json({"jeton": "faux"})
        assert ecran.receive_json()["type"] == "erreur"
    with client.websocket_connect("/admin/appels/direct") as ecran:
        ecran.send_json({"jeton": "jeton-test"})
        assert ecran.receive_json()["type"] == "etat"
        with client.websocket_connect("/v1/appels/flux") as ws:
            ws.send_json({"type": "debut", "cle": cle, "consentement": True})
            ws.receive_json()
            for t in trames(parole(2) + silence(1)):
                ws.send_bytes(t)
            ws.send_json({"type": "fin"})
            lire_jusqua_fin(ws)
        vus = []
        while not vus or vus[-1]["type"] != "fin":
            vus.append(ecran.receive_json())
    assert vus[0]["type"] == "debut" and any(e["type"] == "segment" and e["etat"] == "traduit" for e in vus)


def test_audiosocket_asterisk(client, creer_source, monkeypatch, sans_api):
    creer_source("Ligne verte Asterisk")
    monkeypatch.setattr(audiosocket, "parametres", type(parametres)(**{**parametres.__dict__,
                        "audiosocket_source": "Ligne verte Asterisk", "audiosocket_ips": ("127.0.0.1",)}))

    async def scenario():
        serveur = await audiosocket.demarrer(0, "127.0.0.1")
        port = serveur.sockets[0].getsockname()[1]
        lecteur, ecrivain = await asyncio.open_connection("127.0.0.1", port)
        identifiant = uuid.uuid4()
        ecrivain.write(bytes([0x01]) + (16).to_bytes(2, "big") + identifiant.bytes)
        for t in trames(parole(2) + silence(1)):
            ecrivain.write(bytes([0x10]) + len(t).to_bytes(2, "big") + t)
        ecrivain.write(bytes([0x00, 0x00, 0x00]))
        await ecrivain.drain()
        for _ in range(100):
            if moteur.gestionnaire.recents:
                break
            await asyncio.sleep(0.05)
        ecrivain.close()
        serveur.close()
        return str(identifiant)

    identifiant = asyncio.run(scenario())
    [m] = client.get("/admin/messages", headers=ADMIN).json()
    assert m["id_externe"] == identifiant and m["duree_s"] == 3 and m["audio_disponible"]
