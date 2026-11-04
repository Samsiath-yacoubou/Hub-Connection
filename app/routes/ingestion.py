"""Routes utilisées par les solutions partenaires (authentifiées par leur clé API)."""
import csv
import hmac
import io
import json

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from app.config import parametres
from app.db import get_session
from app.ingestion import ingerer
from app.models import Source
from app.pipeline.executeur import traiter_ids
from app.schemas import LotEntrant, RapportIngestion
from app.securite import source_authentifiee, source_webhook
from app.stockage import enregistrer_audio, extension_audio, supprimer_audio
from app.webhooks import FORMATS, convertir, verifier_signature

router = APIRouter(prefix="/v1", tags=["Solutions partenaires"])

TAILLE_MAX_FICHIER = 10 * 1024 * 1024  # 10 Mo


@router.get("/connexion", summary="Tester sa connexion au hub")
def tester_connexion(source: Source = Depends(source_authentifiee)):
    return {"connecte": True, "source": source.nom, "mode": source.mode}


@router.post("/messages", response_model=RapportIngestion, summary="Envoyer un lot de messages (mode push)")
def envoyer_messages(
    lot: LotEntrant,
    taches: BackgroundTasks,
    source: Source = Depends(source_authentifiee),
    session: Session = Depends(get_session),
):
    rapport, nouveaux = ingerer(session, source, lot.messages)
    taches.add_task(traiter_ids, nouveaux)
    return rapport


@router.post("/fichier", response_model=RapportIngestion, summary="Importer un fichier CSV ou JSON")
async def importer_fichier(
    taches: BackgroundTasks,
    fichier: UploadFile = File(...),
    source: Source = Depends(source_authentifiee),
    session: Session = Depends(get_session),
):
    contenu = await fichier.read(TAILLE_MAX_FICHIER + 1)
    if len(contenu) > TAILLE_MAX_FICHIER:
        raise HTTPException(413, "Fichier trop volumineux (10 Mo maximum)")
    try:
        texte = contenu.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise HTTPException(400, "Le fichier doit être encodé en UTF-8")

    nom = (fichier.filename or "").lower()
    if nom.endswith(".csv"):
        dialecte = csv.Sniffer().sniff(texte[:2048], delimiters=",;\t") if texte.strip() else csv.excel
        enregistrements = list(csv.DictReader(io.StringIO(texte), dialect=dialecte))
    elif nom.endswith(".json"):
        try:
            donnees = json.loads(texte)
        except json.JSONDecodeError as exc:
            raise HTTPException(400, f"JSON invalide : {exc.msg} (ligne {exc.lineno})")
        enregistrements = donnees.get("messages") if isinstance(donnees, dict) else donnees
        if not isinstance(enregistrements, list):
            raise HTTPException(400, "Le JSON doit être une liste de messages, ou {\"messages\": [...]}")
    else:
        raise HTTPException(400, "Formats acceptés : .csv ou .json")

    if not enregistrements:
        raise HTTPException(400, "Le fichier ne contient aucun message")
    rapport, nouveaux = ingerer(session, source, enregistrements)
    taches.add_task(traiter_ids, nouveaux)
    return rapport


@router.post("/audio", response_model=RapportIngestion, summary="Envoyer un enregistrement d'appel (fichier audio + fiche)")
async def envoyer_audio(
    taches: BackgroundTasks,
    fichier: UploadFile = File(..., description="mp3, wav, ogg/opus, m4a, amr, webm..."),
    message: str = Form(..., description='Fiche au format JSON, ex. {"id_externe": "...", "survenu_le": "...", "consentement": true}'),
    source: Source = Depends(source_authentifiee),
    session: Session = Depends(get_session),
):
    try:
        fiche = json.loads(message)
    except json.JSONDecodeError as exc:
        raise HTTPException(400, f"Champ 'message' : JSON invalide ({exc.msg})")
    if not isinstance(fiche, dict):
        raise HTTPException(400, "Champ 'message' : un objet JSON est attendu")
    # Pas de consentement : on refuse avant même d'écrire le fichier sur le disque
    consentement = {**((source.config or {}).get("valeurs_par_defaut") or {}), **fiche}.get("consentement")
    if consentement not in (True, "true", "oui", "1", 1):
        return RapportIngestion(recus=1, refuses_consentement=1)

    taille_max = parametres.taille_max_audio_mo * 1024 * 1024
    octets = await fichier.read(taille_max + 1)
    try:
        chemin = enregistrer_audio(octets, extension_audio(fichier.filename, fichier.content_type))
    except ValueError as exc:
        raise HTTPException(413 if len(octets) > taille_max else 400, str(exc))

    rapport, nouveaux = ingerer(session, source, [{**fiche, "canal": "audio"}], audio_chemin=chemin)
    if not nouveaux:
        supprimer_audio(chemin)  # doublon ou fiche invalide : on ne garde pas un fichier orphelin
    taches.add_task(traiter_ids, nouveaux)
    return rapport


@router.get("/webhooks/meta", response_class=PlainTextResponse, summary="Vérification du webhook par Meta (WhatsApp)")
def verifier_webhook_meta(
    mode: str = Query(..., alias="hub.mode"),
    jeton: str = Query(..., alias="hub.verify_token"),
    defi: str = Query(..., alias="hub.challenge"),
    source: Source = Depends(source_webhook),
):
    attendu = (source.config or {}).get("meta_verify_token")
    if mode != "subscribe" or not attendu or not hmac.compare_digest(jeton, str(attendu)):
        raise HTTPException(403, "Jeton de vérification incorrect")
    return defi


@router.post("/webhooks/{format_}", response_model=RapportIngestion, summary="Recevoir les messages d'un chatbot (WhatsApp, Turn.io, RapidPro)")
async def recevoir_webhook(
    format_: str,
    requete: Request,
    taches: BackgroundTasks,
    source: Source = Depends(source_webhook),
    session: Session = Depends(get_session),
):
    if format_ not in FORMATS:
        raise HTTPException(404, f"Format inconnu (disponibles : {', '.join(FORMATS)})")
    brut = await requete.body()
    if len(brut) > TAILLE_MAX_FICHIER:
        raise HTTPException(413, "Notification trop volumineuse")
    if not verifier_signature(format_, source.config or {}, brut, {k.lower(): v for k, v in requete.headers.items()}):
        raise HTTPException(401, "Signature invalide")
    try:
        corps = json.loads(brut)
    except json.JSONDecodeError:
        raise HTTPException(400, "JSON invalide")
    if not isinstance(corps, dict):
        raise HTTPException(400, "Un objet JSON est attendu")

    enregistrements = convertir(format_, corps)
    if not enregistrements:  # accusés de lecture, statuts de livraison... : rien à enregistrer
        return RapportIngestion()
    rapport, nouveaux = ingerer(session, source, enregistrements)
    taches.add_task(traiter_ids, nouveaux)
    return rapport
