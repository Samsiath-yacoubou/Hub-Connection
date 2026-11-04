"""Routes d'administration : gérer les solutions connectées et suivre les données."""
import csv
import io
from datetime import datetime

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from fastapi.responses import Response, StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import parametres
from app.db import SessionLocal, get_session
from app.models import Message, Source
from app.pipeline.executeur import traiter_ids
from app.schemas import MessageSortie, RapportIngestion, SourceAvecCle, SourceCreation, SourceModification, SourceSortie
from app.securite import admin_requis, generer_cle, hacher_cle
from app.stockage import lire_audio
from app.synchro import synchroniser_source

router = APIRouter(prefix="/admin", tags=["Administration"], dependencies=[Depends(admin_requis)])


def _source_ou_404(session: Session, source_id: int) -> Source:
    source = session.get(Source, source_id)
    if source is None:
        raise HTTPException(404, "Source introuvable")
    return source


def _attribuer_cle(source: Source) -> str:
    cle = generer_cle()
    source.cle_hash = hacher_cle(cle)
    source.prefixe_cle = cle[:12]
    return cle


# ---------- Solutions connectées ----------

@router.post("/sources", response_model=SourceAvecCle, status_code=201, summary="Connecter une nouvelle solution")
def creer_source(donnees: SourceCreation, session: Session = Depends(get_session)):
    connecteur = donnees.config.get("connecteur", "rest")
    if donnees.mode == "pull" and connecteur in ("rest", "rapidpro") and not donnees.config.get("url"):
        raise HTTPException(422, "Une source en mode pull doit avoir une 'url' dans sa config")
    if donnees.mode == "don":
        raise HTTPException(422, "Les sources « don » se créent depuis le Programme Ambassadrices")
    source = Source(**donnees.model_dump())
    cle = _attribuer_cle(source) if donnees.mode in ("push", "fichier") else None
    session.add(source)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(409, "Une source porte déjà ce nom")
    return SourceAvecCle.model_validate(source).model_copy(update={"cle_api": cle})


@router.get("/sources", response_model=list[SourceSortie], summary="Lister les solutions connectées")
def lister_sources(session: Session = Depends(get_session)):
    return session.scalars(select(Source).order_by(Source.id)).all()


@router.get("/sources/{source_id}", response_model=SourceSortie)
def lire_source(source_id: int, session: Session = Depends(get_session)):
    return _source_ou_404(session, source_id)


@router.patch("/sources/{source_id}", response_model=SourceSortie, summary="Activer/désactiver ou modifier la config")
def modifier_source(source_id: int, donnees: SourceModification, session: Session = Depends(get_session)):
    source = _source_ou_404(session, source_id)
    if donnees.actif is not None:
        source.actif = donnees.actif
    if donnees.config is not None:
        source.config = donnees.config
    session.commit()
    return source


@router.post("/sources/{source_id}/cle", response_model=SourceAvecCle, summary="Générer une nouvelle clé API")
def renouveler_cle(source_id: int, session: Session = Depends(get_session)):
    source = _source_ou_404(session, source_id)
    cle = _attribuer_cle(source)  # l'ancienne clé cesse immédiatement de fonctionner
    session.commit()
    return SourceAvecCle.model_validate(source).model_copy(update={"cle_api": cle})


@router.post("/sources/{source_id}/synchroniser", response_model=RapportIngestion, summary="Lancer une synchro (pull)")
def synchroniser(source_id: int, taches: BackgroundTasks, session: Session = Depends(get_session)):
    source = _source_ou_404(session, source_id)
    if source.mode != "pull":
        raise HTTPException(400, "Seules les sources en mode pull se synchronisent")
    try:
        rapport, nouveaux = synchroniser_source(session, source)
    except Exception as exc:
        session.rollback()
        raise HTTPException(502, f"La source n'a pas pu être interrogée : {exc}")
    taches.add_task(traiter_ids, nouveaux)
    return rapport


# ---------- Traitement ----------

@router.get("/etat", summary="État des prises (API de langue, API de classification)")
def etat(session: Session = Depends(get_session)):
    par_statut = dict(session.execute(select(Message.statut, func.count()).group_by(Message.statut)).all())
    return {
        "api_langue_branchee": bool(parametres.langue_api_url),
        "api_classification_branchee": bool(parametres.classification_api_url),
        "messages_par_statut": par_statut,
    }


@router.post("/messages/retraiter", summary="Relancer les messages en attente ou en erreur")
def retraiter(taches: BackgroundTasks, session: Session = Depends(get_session)):
    ids = session.scalars(select(Message.id).where(Message.statut.in_(("en_attente", "erreur", "recu")))).all()
    taches.add_task(traiter_ids, list(ids))
    return {"messages_relances": len(ids)}


# ---------- Consultation et export ----------

def _filtrer(requete, source_id, statut, categorie, langue, zone, depuis, jusqua):
    if source_id is not None:
        requete = requete.where(Message.source_id == source_id)
    if statut:
        requete = requete.where(Message.statut == statut)
    if categorie:
        requete = requete.where(Message.categorie == categorie)
    if langue:
        requete = requete.where(Message.langue == langue)
    if zone:
        requete = requete.where(Message.zone == zone)
    if depuis:
        requete = requete.where(Message.survenu_le >= depuis)
    if jusqua:
        requete = requete.where(Message.survenu_le <= jusqua)
    return requete


@router.get("/messages", response_model=list[MessageSortie], summary="Consulter les messages")
def lister_messages(
    source_id: int | None = None,
    statut: str | None = None,
    categorie: str | None = None,
    langue: str | None = None,
    zone: str | None = None,
    depuis: datetime | None = None,
    jusqua: datetime | None = None,
    limite: int = Query(100, ge=1, le=1000),
    decalage: int = Query(0, ge=0),
    session: Session = Depends(get_session),
):
    requete = _filtrer(select(Message), source_id, statut, categorie, langue, zone, depuis, jusqua)
    return session.scalars(requete.order_by(Message.survenu_le.desc()).offset(decalage).limit(limite)).all()


@router.get("/messages/{message_id}/audio", summary="Écouter l'enregistrement d'un message")
def ecouter(message_id: int, session: Session = Depends(get_session)):
    message = session.get(Message, message_id)
    if message is None or not message.audio_chemin:
        raise HTTPException(404, "Aucun enregistrement stocké pour ce message")
    try:
        octets, type_mime = lire_audio(message.audio_chemin)
    except (OSError, ValueError) as exc:
        raise HTTPException(500, f"Enregistrement illisible : {exc}")
    return Response(octets, media_type=type_mime, headers={"Cache-Control": "no-store"})


@router.get("/statistiques", summary="Répartition des messages (catégorie, langue, zone, source)")
def statistiques(session: Session = Depends(get_session)):
    def compter(colonne):
        return {str(k): n for k, n in session.execute(select(colonne, func.count()).group_by(colonne)).all()}

    noms = dict(session.execute(select(Source.id, Source.nom)).all())
    return {
        "total": session.scalar(select(func.count(Message.id))),
        "par_categorie": compter(Message.categorie),
        "par_langue": compter(Message.langue),
        "par_zone": compter(Message.zone),
        "par_methode": compter(Message.methode),
        "par_source": {noms.get(int(k), k): n for k, n in compter(Message.source_id).items()},
    }


COLONNES_EXPORT = [
    "id", "source_id", "survenu_le", "canal", "langue", "texte_fr", "categorie",
    "classe_par", "methode", "zone", "tranche_age", "statut",
]


@router.get("/export.csv", summary="Exporter les messages en CSV (ouvrable dans Excel)")
def exporter(
    source_id: int | None = None,
    statut: str | None = None,
    categorie: str | None = None,
    langue: str | None = None,
    zone: str | None = None,
    depuis: datetime | None = None,
    jusqua: datetime | None = None,
):
    requete = _filtrer(select(Message), source_id, statut, categorie, langue, zone, depuis, jusqua)

    def lignes():
        # Session propre au flux : celle de la requête peut être fermée avant la fin de l'envoi.
        with SessionLocal() as session:
            yield from _lignes_csv(session, requete)

    return StreamingResponse(
        lignes(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=messages.csv"},
    )


def _lignes_csv(session: Session, requete):
    tampon = io.StringIO()
    ecrivain = csv.writer(tampon, delimiter=";")
    tampon.write("\ufeff")  # pour qu'Excel lise bien les accents
    ecrivain.writerow(COLONNES_EXPORT)
    for message in session.scalars(requete.order_by(Message.survenu_le)):
        ecrivain.writerow([getattr(message, c) for c in COLONNES_EXPORT])
        yield tampon.getvalue()
        tampon.seek(0)
        tampon.truncate()
    yield tampon.getvalue()
