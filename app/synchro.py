"""Synchronisation des sources en mode pull."""
import asyncio
import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import parametres
from app.connecteurs.registre import creer_connecteur
from app.db import SessionLocal
from app.ingestion import ingerer
from app.models import Source, maintenant
from app.pipeline.executeur import traiter_ids
from app.schemas import RapportIngestion

log = logging.getLogger("hub.synchro")


def synchroniser_source(session: Session, source: Source) -> tuple[RapportIngestion, list[int]]:
    connecteur = creer_connecteur(source)
    enregistrements, curseur = connecteur.recuperer(source.curseur_synchro)
    rapport, nouveaux = ingerer(session, source, enregistrements)
    source.curseur_synchro = curseur
    source.derniere_synchro = maintenant()
    session.commit()
    return rapport, nouveaux


def synchroniser_tout() -> None:
    with SessionLocal() as session:
        sources = session.scalars(select(Source).where(Source.mode == "pull", Source.actif.is_(True))).all()
        for source in sources:
            if (source.config or {}).get("demo"):
                continue  # sources fictives générées par demo/generer_donnees.py
            try:
                rapport, nouveaux = synchroniser_source(session, source)
                log.info("Synchro %s : %s", source.nom, rapport.model_dump(exclude={"erreurs"}))
                traiter_ids(nouveaux)
            except Exception as exc:
                session.rollback()
                log.error("Synchro %s impossible : %s", source.nom, exc)


async def boucle_synchro() -> None:
    while True:
        await asyncio.to_thread(synchroniser_tout)
        await asyncio.sleep(parametres.intervalle_synchro_s)
