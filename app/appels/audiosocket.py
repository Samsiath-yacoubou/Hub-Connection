"""Serveur AudioSocket pour Asterisk / FreePBX (le plus courant dans les centres d'appels).

Dans le plan de numérotation d'Asterisk, après le message d'accueil qui recueille le consentement :
    same => n,AudioSocket(${UNIQUEID_EN_UUID},<adresse-du-hub>:<HUB_AUDIOSOCKET_PORT>)
ou, pour écouter sans interrompre la conversation, via ChanSpy / une branche « snoop » de l'ARI.

Protocole : trames [type 1 octet][longueur 2 octets][données]
  0x01 identifiant de l'appel (UUID 16 octets) · 0x10 son PCM 16 bits 8 kHz mono · 0x00 raccroché · 0xff erreur

AudioSocket ne transporte pas de clé : seules les adresses IP de HUB_AUDIOSOCKET_IPS sont acceptées,
et tous les appels sont rattachés à la source HUB_AUDIOSOCKET_SOURCE (nom exact dans le hub).
"""
import asyncio
import contextlib
import logging
import uuid

from sqlalchemy import select

from app.appels.moteur import gestionnaire
from app.config import parametres
from app.db import SessionLocal
from app.models import Source

log = logging.getLogger("hub.audiosocket")

TYPE_RACCROCHE, TYPE_UUID, TYPE_AUDIO, TYPE_ERREUR = 0x00, 0x01, 0x10, 0xFF


def _source() -> tuple[int, str] | None:
    with SessionLocal() as session:
        source = session.scalar(select(Source).where(Source.nom == parametres.audiosocket_source))
        return (source.id, source.nom) if source and source.actif else None


async def gerer_connexion(lecteur: asyncio.StreamReader, ecrivain: asyncio.StreamWriter) -> None:
    ip = (ecrivain.get_extra_info("peername") or ("?",))[0]
    appel = None
    try:
        if ip not in parametres.audiosocket_ips:
            log.warning("AudioSocket : connexion refusée depuis %s", ip)
            return
        source = _source()
        if source is None:
            log.error("AudioSocket : source « %s » introuvable ou désactivée", parametres.audiosocket_source)
            return
        while True:
            entete = await lecteur.readexactly(3)
            nature, longueur = entete[0], int.from_bytes(entete[1:3], "big")
            donnees = await lecteur.readexactly(longueur) if longueur else b""
            if nature == TYPE_UUID and appel is None:
                # Le consentement est recueilli par le message d'accueil, avant l'envoi vers le hub.
                appel = gestionnaire.ouvrir(source_id=source[0], source_nom=source[1], frequence=8000,
                                            id_externe=str(uuid.UUID(bytes=donnees)) if len(donnees) == 16 else None)
            elif nature == TYPE_AUDIO and appel:
                await appel.recevoir("mixte", donnees)
            elif nature in (TYPE_RACCROCHE, TYPE_ERREUR):
                break
    except (asyncio.IncompleteReadError, ConnectionError):
        pass  # raccroché sans trame de fin
    finally:
        if appel:
            await appel.terminer()
        ecrivain.close()
        with contextlib.suppress(Exception):
            await ecrivain.wait_closed()


async def demarrer(port: int, hote: str = "0.0.0.0") -> asyncio.Server:
    serveur = await asyncio.start_server(gerer_connexion, hote, port)
    log.info("AudioSocket : en écoute sur le port %s (IP autorisées : %s)", port, ", ".join(parametres.audiosocket_ips))
    return serveur
