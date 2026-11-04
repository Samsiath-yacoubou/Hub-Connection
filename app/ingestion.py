"""Réception des données, quel que soit le canal (push, pull, fichier)."""
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.anonymisation import masquer_texte, pseudonymiser
from app.mapping import appliquer_mapping
from app.models import Message, Source
from app.schemas import MessageEntrant, RapportIngestion


def _resumer_erreur(exc: Exception) -> str:
    # On ne renvoie jamais les valeurs reçues : elles peuvent contenir des données personnelles.
    if isinstance(exc, ValidationError):
        return "; ".join(f"{'.'.join(map(str, e['loc'])) or 'message'} : {e['msg']}" for e in exc.errors())
    return str(exc)


def ingerer(
    session: Session, source: Source, enregistrements: list[dict[str, Any]], audio_chemin: str | None = None
) -> tuple[RapportIngestion, list[int]]:
    """Valide, anonymise, dédoublonne et enregistre. Renvoie le rapport et les ids des nouveaux messages."""
    config = source.config or {}
    mapping = config.get("mapping")
    defauts = config.get("valeurs_par_defaut") or {}

    rapport = RapportIngestion(recus=len(enregistrements))
    nouveaux: list[Message] = []
    vus: set[str] = set()

    for index, brut in enumerate(enregistrements):
        try:
            if not isinstance(brut, dict):
                raise ValueError("chaque message doit être un objet JSON")
            entrant = MessageEntrant.model_validate(
                {**defauts, **appliquer_mapping(brut, mapping)}, context={"audio_fourni": audio_chemin is not None}
            )
        except (ValidationError, ValueError) as exc:
            rapport.erreurs.append({"index": index, "detail": _resumer_erreur(exc)})
            continue

        if not entrant.consentement:
            rapport.refuses_consentement += 1
            continue

        deja_en_base = session.scalar(
            select(Message.id).where(Message.source_id == source.id, Message.id_externe == entrant.id_externe)
        )
        if entrant.id_externe in vus or deja_en_base:
            rapport.doublons += 1
            continue
        vus.add(entrant.id_externe)

        message = Message(
            source_id=source.id,
            id_externe=entrant.id_externe,
            canal=entrant.canal,
            contenu=masquer_texte(entrant.contenu),
            audio_url=entrant.audio_url,
            audio_chemin=audio_chemin,
            langue=entrant.langue.lower() if entrant.langue else None,
            survenu_le=entrant.survenu_le,
            zone=entrant.zone,
            tranche_age=entrant.tranche_age,
            methode=entrant.methode,
            personne_hash=pseudonymiser(source.id, entrant.id_personne),
            duree_s=entrant.duree_s,
            motif_declare=entrant.motif_declare,
            issue_appel=entrant.issue_appel,
            conseillere_hash=pseudonymiser(source.id, entrant.id_conseillere),
            extra=entrant.extra,
            statut="recu",
        )
        session.add(message)
        nouveaux.append(message)

    session.commit()
    rapport.crees = len(nouveaux)
    return rapport, [m.id for m in nouveaux]
