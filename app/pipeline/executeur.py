"""Enchaîne les étapes de traitement sur chaque message reçu."""
import logging

from sqlalchemy import select

from app.config import parametres
from app.db import SessionLocal
from app.models import Message, maintenant
from app.pipeline.classification import EtapeClassification
from app.pipeline.langue import EtapeLangue
from app.pipeline.media import EtapeMedia

log = logging.getLogger("hub.pipeline")


def etapes_par_defaut() -> list:
    # L'ordre compte : on récupère l'audio, puis on traduit, puis on classe le texte traduit.
    return [
        EtapeMedia(),
        EtapeLangue(parametres.langue_api_url, parametres.langue_api_cle, type_api=parametres.langue_api_type),
        EtapeClassification(parametres.classification_api_url, parametres.classification_api_cle),
    ]


def traiter_message(message: Message, etapes: list) -> None:
    for etape in etapes:
        try:
            complet = etape.traiter(message)
        except Exception as exc:
            log.warning("Message %s : échec de l'étape %s : %s", message.id, etape.nom, exc)
            message.statut = "erreur"
            message.erreur = f"{etape.nom} : {exc}"[:1000]
            return
        if not complet:
            message.statut = "en_attente"
            message.erreur = f"{etape.nom} : service non branché ou données manquantes"
            return
    message.statut = "traite"
    message.erreur = None
    message.traite_le = maintenant()


def traiter_ids(ids: list[int], etapes: list | None = None) -> None:
    if not ids:
        return
    etapes = etapes or etapes_par_defaut()
    with SessionLocal() as session:
        for message in session.scalars(select(Message).where(Message.id.in_(ids))):
            traiter_message(message, etapes)
            session.commit()
