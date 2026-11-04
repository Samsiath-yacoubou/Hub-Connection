"""Protection des données : rien d'identifiant ne doit être stocké en clair."""
import hashlib
import hmac
import re

from app.config import parametres

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
# Numéros de téléphone : 8 chiffres ou plus, éventuellement séparés par des espaces, points ou tirets
_TELEPHONE = re.compile(r"(?<!\w)\+?\d(?:[\s.-]?\d){7,}(?!\w)")


def masquer_texte(texte: str | None) -> str | None:
    if not texte:
        return texte
    texte = _EMAIL.sub("[email]", texte)
    return _TELEPHONE.sub("[telephone]", texte)


def pseudonymiser(source_id: int, id_personne: str | None) -> str | None:
    """Même personne + même source -> même pseudonyme, sans pouvoir retrouver l'identifiant d'origine."""
    if not id_personne:
        return None
    donnee = f"{source_id}:{id_personne}".encode()
    return hmac.new(parametres.sel_anonymisation.encode(), donnee, hashlib.sha256).hexdigest()
