import hashlib
import hmac
import secrets
from dataclasses import dataclass

from fastapi import Depends, Header, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import parametres
from app.db import get_session
from app.models import Institution, Source, maintenant


def generer_cle() -> str:
    return "hub_" + secrets.token_urlsafe(32)


def hacher_cle(cle: str) -> str:
    return hashlib.sha256(cle.encode()).hexdigest()


def trouver_source(session: Session, cle: str | None) -> Source:
    source = session.scalar(select(Source).where(Source.cle_hash == hacher_cle(cle))) if cle else None
    if source is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Clé API invalide")
    if not source.actif:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Cette source est désactivée")
    return source


def source_authentifiee(
    x_api_key: str = Header(..., description="Clé API de la solution partenaire"),
    session: Session = Depends(get_session),
) -> Source:
    return trouver_source(session, x_api_key)


def source_webhook(
    x_api_key: str | None = Header(None, description="Clé API (recommandé)"),
    cle: str | None = Query(None, description="Clé API dans l'adresse, pour les plateformes qui ne permettent pas d'en-tête (Meta)"),
    session: Session = Depends(get_session),
) -> Source:
    return trouver_source(session, x_api_key or cle)


def admin_requis(authorization: str = Header(..., description="Bearer <jeton administrateur>")) -> None:
    attendu = f"Bearer {parametres.admin_token}"
    if not hmac.compare_digest(authorization.encode(), attendu.encode()):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Jeton administrateur invalide")


@dataclass(frozen=True)
class Lecteur:
    """Qui consulte les données : l'administration, ou une institution avec son niveau d'accès."""

    role: str  # admin | institution
    nom: str
    niveau: str  # agrege | detaille
    institution_id: int | None = None

    @property
    def acces_detaille(self) -> bool:
        return self.niveau == "detaille"


def lecteur_donnees(
    authorization: str = Header(..., description="Bearer <jeton administrateur ou clé institution>"),
    session: Session = Depends(get_session),
) -> Lecteur:
    jeton = authorization.removeprefix("Bearer ").strip()
    if jeton and hmac.compare_digest(jeton.encode(), parametres.admin_token.encode()):
        return Lecteur("admin", "Administration", "detaille")
    institution = session.scalar(select(Institution).where(Institution.cle_hash == hacher_cle(jeton))) if jeton else None
    if institution is None or not institution.actif:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Clé d'accès invalide ou désactivée")
    institution.dernier_acces = maintenant()
    session.commit()
    return Lecteur("institution", institution.nom, institution.niveau, institution.id)
