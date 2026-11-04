from app.connecteurs.base import Connecteur
from app.connecteurs.facebook_page import ConnecteurFacebookPage
from app.connecteurs.rapidpro import ConnecteurRapidPro
from app.connecteurs.rest import ConnecteurRest
from app.models import Source

# Ajouter ici chaque nouveau type de connecteur.
CONNECTEURS: dict[str, type[Connecteur]] = {
    "rest": ConnecteurRest,
    "rapidpro": ConnecteurRapidPro,
    "facebook_page": ConnecteurFacebookPage,
}


def creer_connecteur(source: Source) -> Connecteur:
    nom = (source.config or {}).get("connecteur", "rest")
    if nom not in CONNECTEURS:
        raise ValueError(f"connecteur inconnu : {nom} (disponibles : {', '.join(CONNECTEURS)})")
    return CONNECTEURS[nom](source)
