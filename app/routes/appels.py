"""Appels en temps réel : réception du son en direct et écran de suivi.

Protocole générique (WebSocket /v1/appels/flux) — pour FreeSWITCH (mod_audio_stream),
Asterisk (chan_websocket / ARI) ou tout logiciel de centre d'appels :
  1. message JSON {"type": "debut", "cle": "hub_...", "id_appel": "...", "consentement": true,
                   "langue": "fon", "format": {"encodage": "pcm16" | "mulaw", "frequence": 8000},
                   "appelant": "+229...", "zone": "Zou"}
  2. le son : trames binaires (piste « mixte »), ou JSON {"type": "audio", "piste": "appelante" | "conseillere", "donnees": "<base64>"}
  3. {"type": "fin"} (ou simple fermeture de la connexion)
Le hub renvoie en direct {"type": "segment", ...} avec transcription et traduction, puis {"type": "fin", "message_id": ...}.

Twilio (WebSocket /v1/appels/twilio) : protocole « Media Streams » natif, <Stream track="both_tracks">,
avec les paramètres personnalisés <Parameter name="cle"> et <Parameter name="consentement" value="true">.
"""
import asyncio
import base64
import binascii
import contextlib
import hmac
import json

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect
from sqlalchemy import select

from app.appels.audio import mulaw_vers_pcm16
from app.appels.moteur import PISTES, gestionnaire
from app.config import parametres
from app.db import SessionLocal
from app.models import Source
from app.securite import admin_requis, hacher_cle

router = APIRouter(tags=["Appels en temps réel"])

FREQUENCES = (8000, 16000, 22050, 24000, 44100, 48000)
DELAI_DEBUT_S = 10
POLITIQUE = 1008  # code WebSocket « violation de politique »


def _source(cle: str | None) -> tuple[int, str] | None:
    if not cle:
        return None
    with SessionLocal() as session:
        source = session.scalar(select(Source).where(Source.cle_hash == hacher_cle(cle)))
        return (source.id, source.nom) if source and source.actif else None


async def _refuser(ws: WebSocket, detail: str) -> None:
    with contextlib.suppress(Exception):
        await ws.send_json({"type": "erreur", "detail": detail})
        await ws.close(code=POLITIQUE)


async def _relayer(ws: WebSocket, file: asyncio.Queue) -> None:
    while True:
        await ws.send_json(await file.get())


@router.websocket("/v1/appels/flux")
async def flux_generique(ws: WebSocket, cle: str | None = None):
    await ws.accept()
    try:
        debut = json.loads(await asyncio.wait_for(ws.receive_text(), DELAI_DEBUT_S))
    except (asyncio.TimeoutError, json.JSONDecodeError, WebSocketDisconnect, KeyError):
        return await _refuser(ws, "Premier message attendu : {\"type\": \"debut\", ...}")
    if not isinstance(debut, dict) or debut.get("type") != "debut":
        return await _refuser(ws, "Premier message attendu : {\"type\": \"debut\", ...}")
    source = _source(cle or debut.get("cle"))
    if source is None:
        return await _refuser(ws, "Clé API invalide ou source désactivée")
    if debut.get("consentement") is not True:
        return await _refuser(ws, "Sans consentement de l'appelante, l'appel n'est pas transmis")
    format_ = debut.get("format") or {}
    encodage, frequence = format_.get("encodage", "pcm16"), int(format_.get("frequence", 8000))
    if encodage not in ("pcm16", "mulaw") or frequence not in FREQUENCES:
        return await _refuser(ws, f"Format non pris en charge (encodage pcm16 ou mulaw, fréquence parmi {FREQUENCES})")
    decoder = mulaw_vers_pcm16 if encodage == "mulaw" else (lambda octets: octets)

    appel = gestionnaire.ouvrir(source_id=source[0], source_nom=source[1], id_externe=debut.get("id_appel"), frequence=frequence,
                                langue=debut.get("langue"), appelant=debut.get("appelant"), zone=debut.get("zone"),
                                tranche_age=debut.get("tranche_age"))
    file = asyncio.Queue(maxsize=1000)
    appel.ecouteurs.add(file)
    await ws.send_json({"type": "accepte", "appel_id": appel.id})
    relais = asyncio.create_task(_relayer(ws, file))
    try:
        while True:
            message = await ws.receive()
            if message["type"] == "websocket.disconnect":
                break
            if message.get("bytes"):
                await appel.recevoir("mixte", decoder(message["bytes"]))
            elif message.get("text"):
                with contextlib.suppress(json.JSONDecodeError, binascii.Error, TypeError):
                    donnees = json.loads(message["text"])
                    if donnees.get("type") == "fin":
                        break
                    if donnees.get("type") == "audio" and donnees.get("piste", "mixte") in PISTES:
                        await appel.recevoir(donnees.get("piste", "mixte"), decoder(base64.b64decode(donnees["donnees"])))
    finally:
        await appel.terminer()
        relais.cancel()
        with contextlib.suppress(Exception):
            while not file.empty():
                await ws.send_json(file.get_nowait())
            await ws.close()
        appel.ecouteurs.discard(file)


@router.websocket("/v1/appels/twilio")
async def flux_twilio(ws: WebSocket, cle: str | None = None):
    await ws.accept()
    appel = None
    pistes = {"inbound": "appelante", "outbound": "conseillere"}
    try:
        while True:
            evenement = json.loads(await ws.receive_text())
            nature = evenement.get("event")
            if nature == "start":
                depart = evenement.get("start") or {}
                params = depart.get("customParameters") or {}
                source = _source(cle or params.get("cle"))
                if source is None or str(params.get("consentement")).lower() != "true":
                    await ws.close(code=POLITIQUE)
                    return
                appel = gestionnaire.ouvrir(source_id=source[0], source_nom=source[1], id_externe=depart.get("callSid"),
                                            frequence=8000, langue=params.get("langue"), appelant=params.get("appelant"),
                                            zone=params.get("zone"))
            elif nature == "media" and appel:
                media = evenement.get("media") or {}
                await appel.recevoir(pistes.get(media.get("track"), "mixte"), mulaw_vers_pcm16(base64.b64decode(media["payload"])))
            elif nature == "stop":
                break
    except (WebSocketDisconnect, json.JSONDecodeError, KeyError, binascii.Error):
        pass
    finally:
        if appel:
            await appel.terminer()
        with contextlib.suppress(Exception):
            await ws.close()


# ---------- Écran « Appels en direct » ----------

@router.get("/admin/appels", dependencies=[Depends(admin_requis)], summary="Appels en cours et récents")
def appels_en_cours():
    return gestionnaire.etat()


@router.websocket("/admin/appels/direct")
async def suivi_direct(ws: WebSocket):
    """Le navigateur s'authentifie par son premier message {"jeton": "..."} (pas de jeton dans l'adresse)."""
    await ws.accept()
    try:
        auth = json.loads(await asyncio.wait_for(ws.receive_text(), DELAI_DEBUT_S))
    except (asyncio.TimeoutError, json.JSONDecodeError, WebSocketDisconnect):
        return await _refuser(ws, "Authentification attendue")
    if not isinstance(auth, dict) or not hmac.compare_digest(str(auth.get("jeton", "")).encode(), parametres.admin_token.encode()):
        return await _refuser(ws, "Jeton administrateur invalide")

    file = gestionnaire.abonner()
    try:
        await ws.send_json(gestionnaire.etat())
        reception = asyncio.create_task(ws.receive())
        while True:
            lecture = asyncio.create_task(file.get())
            fini, _ = await asyncio.wait({lecture, reception}, return_when=asyncio.FIRST_COMPLETED)
            if reception in fini:
                lecture.cancel()
                if reception.result()["type"] == "websocket.disconnect":
                    break
                reception = asyncio.create_task(ws.receive())  # message du navigateur (ignoré)
                continue
            await ws.send_json(lecture.result())
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        gestionnaire.desabonner(file)
