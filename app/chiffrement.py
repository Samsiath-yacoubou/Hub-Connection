"""Chiffrement des données sensibles stockées par le hub (fichiers audio, jetons de connexion)."""
import base64
import hashlib
import logging

from cryptography.fernet import Fernet, InvalidToken

from app.config import parametres

log = logging.getLogger("hub.chiffrement")


def _fernet() -> Fernet:
    if parametres.cle_chiffrement:
        return Fernet(parametres.cle_chiffrement.encode())
    # Développement et tests uniquement : clé dérivée du sel. En production, définir HUB_CLE_CHIFFREMENT.
    log.warning("HUB_CLE_CHIFFREMENT n'est pas défini : clé de développement utilisée.")
    cle = base64.urlsafe_b64encode(hashlib.sha256(b"dev:" + parametres.sel_anonymisation.encode()).digest())
    return Fernet(cle)


_f = _fernet()


def chiffrer(octets: bytes) -> bytes:
    return _f.encrypt(octets)


def dechiffrer(octets: bytes, ttl_s: int | None = None) -> bytes:
    """ttl_s : refuse une donnée chiffrée il y a plus de ttl_s secondes (liens temporaires)."""
    try:
        return _f.decrypt(octets, ttl=ttl_s)
    except InvalidToken as exc:
        raise ValueError("donnée illisible : clé de chiffrement différente ou fichier altéré") from exc


def chiffrer_texte(texte: str) -> str:
    return chiffrer(texte.encode()).decode()


def dechiffrer_texte(texte: str, ttl_s: int | None = None) -> str:
    return dechiffrer(texte.encode(), ttl_s).decode()
