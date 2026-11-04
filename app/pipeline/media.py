"""Récupération des notes vocales WhatsApp.

Meta et Turn.io n'envoient qu'un identifiant de média : le hub télécharge le fichier, le chiffre
et le stocke, puis l'étape « langue » peut l'envoyer à l'API de langue.

Config de la source :
    Meta : "meta_access_token": "${WHATSAPP_TOKEN}"
    Turn : "turn_api_url": "https://whatsapp.turn.io", "turn_token": "${TURN_TOKEN}"
"""
import os

import httpx

from app.config import parametres
from app.models import Message
from app.stockage import enregistrer_audio, extension_audio


class EtapeMedia:
    nom = "media"

    def __init__(self, client: httpx.Client | None = None, timeout_s: float = 60):
        self.client = client
        self.timeout_s = timeout_s

    def traiter(self, message: Message) -> bool:
        media_id = (message.extra or {}).get("meta_media_id")
        if message.audio_chemin or not media_id:
            return True  # rien à télécharger
        config = message.source.config or {}
        fournisseur = message.extra.get("media_fournisseur", "meta")
        client = self.client or httpx.Client(timeout=self.timeout_s, follow_redirects=True)
        try:
            if fournisseur == "turn":
                jeton = os.path.expandvars(config.get("turn_token") or "")
                base = (config.get("turn_api_url") or "").rstrip("/")
                if not jeton or not base or "$" in jeton:
                    return False  # identifiants Turn.io pas encore configurés
                reponse = client.get(f"{base}/v1/media/{media_id}", headers={"Authorization": f"Bearer {jeton}"})
            else:
                jeton = os.path.expandvars(config.get("meta_access_token") or "")
                if not jeton or "$" in jeton:
                    return False  # jeton WhatsApp pas encore configuré
                en_tetes = {"Authorization": f"Bearer {jeton}"}
                infos = client.get(f"https://graph.facebook.com/{parametres.meta_graph_version}/{media_id}", headers=en_tetes)
                infos.raise_for_status()
                reponse = client.get(infos.json()["url"], headers=en_tetes)
            reponse.raise_for_status()
        finally:
            if self.client is None:
                client.close()

        type_mime = message.extra.get("media_type") or reponse.headers.get("content-type")
        message.audio_chemin = enregistrer_audio(reponse.content, extension_audio(None, type_mime))
        return True
