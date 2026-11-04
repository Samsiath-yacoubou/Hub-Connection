"""Stockage des enregistrements audio, toujours chiffrés sur le disque."""
import secrets
from pathlib import Path

from app.chiffrement import chiffrer, dechiffrer
from app.config import parametres

# Formats acceptés : extension -> type MIME (les notes vocales WhatsApp sont en OGG/Opus)
FORMATS_AUDIO = {
    "mp3": "audio/mpeg",
    "wav": "audio/wav",
    "ogg": "audio/ogg",
    "opus": "audio/ogg",
    "oga": "audio/ogg",
    "m4a": "audio/mp4",
    "aac": "audio/aac",
    "amr": "audio/amr",
    "webm": "audio/webm",
    "flac": "audio/flac",
}
TYPE_VERS_EXTENSION = {"audio/mpeg": "mp3", "audio/wav": "wav", "audio/x-wav": "wav", "audio/ogg": "ogg", "audio/mp4": "m4a",
                       "audio/aac": "aac", "audio/amr": "amr", "audio/webm": "webm", "audio/flac": "flac"}


def _racine() -> Path:
    racine = Path(parametres.stockage_dir).resolve() / "audio"
    racine.mkdir(parents=True, exist_ok=True)
    return racine


def extension_audio(nom_fichier: str | None, type_mime: str | None) -> str:
    extension = (nom_fichier or "").rsplit(".", 1)[-1].lower() if "." in (nom_fichier or "") else ""
    if extension in FORMATS_AUDIO:
        return extension
    if extension:  # une extension non audio (.exe, .pdf...) est refusée, quel que soit le type annoncé
        raise ValueError(f"format audio non accepté (formats : {', '.join(sorted(FORMATS_AUDIO))})")
    type_mime = (type_mime or "").split(";")[0].strip().lower()
    if type_mime in TYPE_VERS_EXTENSION:
        return TYPE_VERS_EXTENSION[type_mime]
    raise ValueError(f"format audio non accepté (formats : {', '.join(sorted(FORMATS_AUDIO))})")


def ressemble_a_de_l_audio(octets: bytes) -> bool:
    """Vérifie la signature réelle du fichier (premiers octets) au lieu de croire le nom ou le type annoncé."""
    debut = octets[:16]
    return (
        debut.startswith((b"ID3", b"RIFF", b"OggS", b"#!AMR", b"fLaC", bytes.fromhex("1a45dfa3")))  # dernier : webm
        or debut[4:8] == b"ftyp"                                     # m4a / mp4
        or (len(debut) > 1 and debut[0] == 0xFF and debut[1] & 0xE0 == 0xE0)  # trame mp3 / aac sans en-tête
    )


def enregistrer_audio(octets: bytes, extension: str) -> str:
    """Chiffre et enregistre le fichier ; renvoie son chemin relatif (stocké en base)."""
    if extension not in FORMATS_AUDIO:
        raise ValueError("format audio non accepté")
    if len(octets) > parametres.taille_max_audio_mo * 1024 * 1024:
        raise ValueError(f"fichier audio trop volumineux ({parametres.taille_max_audio_mo} Mo maximum)")
    if not octets:
        raise ValueError("fichier audio vide")
    if not ressemble_a_de_l_audio(octets):
        raise ValueError("le contenu du fichier n'est pas un enregistrement audio reconnu")
    nom = f"{secrets.token_hex(16)}.{extension}.chiffre"
    (_racine() / nom).write_bytes(chiffrer(octets))
    return nom


def _chemin_sur(nom: str) -> Path:
    chemin = (_racine() / nom).resolve()
    if chemin.parent != _racine():  # empêche toute sortie du dossier de stockage
        raise ValueError("chemin audio invalide")
    return chemin


def lire_audio(nom: str) -> tuple[bytes, str]:
    """Renvoie le contenu déchiffré et son type MIME."""
    octets = dechiffrer(_chemin_sur(nom).read_bytes())
    extension = nom.split(".")[1]
    return octets, FORMATS_AUDIO.get(extension, "application/octet-stream")


def supprimer_audio(nom: str | None) -> None:
    if nom:
        _chemin_sur(nom).unlink(missing_ok=True)
