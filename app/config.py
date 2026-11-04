"""Paramètres du hub, lus depuis les variables d'environnement ou le fichier .env (voir .env.example)."""
import os
from dataclasses import dataclass
from pathlib import Path

FICHIER_ENV = Path(__file__).resolve().parent.parent / ".env"


def _charger_fichier_env(chemin: Path) -> None:
    """Lit les lignes NOM=valeur du .env. Une variable déjà définie dans l'environnement est prioritaire."""
    if not chemin.is_file():
        return
    for ligne in chemin.read_text(encoding="utf-8").splitlines():
        ligne = ligne.strip()
        if not ligne or ligne.startswith("#") or "=" not in ligne:
            continue
        nom, valeur = ligne.split("=", 1)
        os.environ.setdefault(nom.strip(), valeur.strip().strip('"').strip("'"))


_charger_fichier_env(FICHIER_ENV)


def _env(nom: str, defaut: str | None = None) -> str | None:
    valeur = os.environ.get(nom)
    return valeur if valeur not in (None, "") else defaut


@dataclass(frozen=True)
class Parametres:
    database_url: str
    admin_token: str
    # Prise n°1 : API de langue (détection, transcription, traduction en français)
    langue_api_url: str | None
    langue_api_cle: str | None
    langue_api_type: str  # generique | enarilab
    # Prise n°2 : API de classification (IA)
    classification_api_url: str | None
    classification_api_cle: str | None
    # Sel secret pour pseudonymiser les identifiants des personnes
    sel_anonymisation: str
    # Synchronisation automatique des sources en mode "pull"
    synchro_auto: bool
    intervalle_synchro_s: int
    # Chiffrement des fichiers audio et des jetons de connexion (clé Fernet)
    cle_chiffrement: str | None
    stockage_dir: str
    taille_max_audio_mo: int
    # Adresses publiques : retour de connexion Facebook, liens d'invitation
    url_publique: str
    url_interface: str
    # Application Meta (Facebook, Instagram, WhatsApp)
    meta_app_id: str | None
    meta_app_secret: str | None
    meta_graph_version: str
    # Appels en temps réel (ligne verte)
    appels_segment_max_s: float
    appels_segment_min_s: float
    appels_silence_s: float
    appels_seuil_parole: int
    appels_conserver_audio: bool
    audiosocket_port: int | None
    audiosocket_source: str | None
    audiosocket_ips: tuple[str, ...]
    # Jeux de données : effectifs agrégés en dessous de ce seuil masqués (secret statistique ; 0 = désactivé)
    seuil_secret: int


def charger_parametres() -> Parametres:
    return Parametres(
        database_url=_env("HUB_DATABASE_URL", "sqlite:///./hub.db"),
        admin_token=_env("HUB_ADMIN_TOKEN", "changez-moi"),
        langue_api_url=_env("HUB_LANGUE_API_URL"),
        langue_api_cle=_env("HUB_LANGUE_API_CLE"),
        langue_api_type=_env("HUB_LANGUE_API_TYPE", "generique").lower(),
        classification_api_url=_env("HUB_CLASSIFICATION_API_URL"),
        classification_api_cle=_env("HUB_CLASSIFICATION_API_CLE"),
        sel_anonymisation=_env("HUB_SEL_ANONYMISATION", "sel-de-developpement"),
        synchro_auto=_env("HUB_SYNCHRO_AUTO", "true").lower() in ("1", "true", "oui"),
        intervalle_synchro_s=int(_env("HUB_INTERVALLE_SYNCHRO_S", "300")),
        cle_chiffrement=_env("HUB_CLE_CHIFFREMENT"),
        stockage_dir=_env("HUB_STOCKAGE_DIR", "./stockage"),
        taille_max_audio_mo=int(_env("HUB_TAILLE_MAX_AUDIO_MO", "50")),
        url_publique=_env("HUB_URL_PUBLIQUE", "http://localhost:5173").rstrip("/"),
        url_interface=_env("HUB_URL_INTERFACE", "http://localhost:5173").rstrip("/"),
        meta_app_id=_env("META_APP_ID"),
        meta_app_secret=_env("META_APP_SECRET"),
        meta_graph_version=_env("META_GRAPH_VERSION", "v23.0"),
        appels_segment_max_s=float(_env("HUB_APPELS_SEGMENT_MAX_S", "8")),
        appels_segment_min_s=float(_env("HUB_APPELS_SEGMENT_MIN_S", "1.5")),
        appels_silence_s=float(_env("HUB_APPELS_SILENCE_S", "0.7")),
        appels_seuil_parole=int(_env("HUB_APPELS_SEUIL_PAROLE", "500")),
        appels_conserver_audio=_env("HUB_APPELS_CONSERVER_AUDIO", "true").lower() in ("1", "true", "oui"),
        audiosocket_port=int(_env("HUB_AUDIOSOCKET_PORT")) if _env("HUB_AUDIOSOCKET_PORT") else None,
        audiosocket_source=_env("HUB_AUDIOSOCKET_SOURCE"),
        audiosocket_ips=tuple(ip.strip() for ip in _env("HUB_AUDIOSOCKET_IPS", "127.0.0.1").split(",")),
        seuil_secret=int(_env("HUB_SEUIL_SECRET", "5")),
    )


parametres = charger_parametres()
