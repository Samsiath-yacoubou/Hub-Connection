"""Connecteur RapidPro / TextIt : lit les messages reçus par le chatbot.

Config de la source (exemple) :
{
  "connecteur": "rapidpro",
  "url": "https://textit.com",                 # ou l'adresse de votre serveur RapidPro
  "jeton": "${RAPIDPRO_TOKEN}",                # Paramètres du compte > Jeton d'API
  "valeurs_par_defaut": {"consentement": true, "langue": "fr"}
}
"""
import os

import httpx

from app.connecteurs.base import Connecteur

PAGES_MAX = 20  # au plus 20 pages (environ 5 000 messages) par synchronisation


class ConnecteurRapidPro(Connecteur):
    def __init__(self, source, client: httpx.Client | None = None):
        super().__init__(source)
        self._client = client

    def recuperer(self, curseur):
        base = (self.config.get("url") or "").rstrip("/")
        jeton = os.path.expandvars(self.config.get("jeton") or "")
        if not base or not jeton or "$" in jeton:
            raise ValueError("config 'url' et 'jeton' requises pour le connecteur rapidpro")

        params = {"folder": "incoming"}
        if curseur:
            params["after"] = curseur
        adresse, enregistrements = f"{base}/api/v2/messages.json", []
        client = self._client or httpx.Client(timeout=self.config.get("timeout_s", 30))
        try:
            for _ in range(PAGES_MAX):
                reponse = client.get(adresse, params=params, headers={"Authorization": f"Token {jeton}"})
                reponse.raise_for_status()
                corps = reponse.json()
                enregistrements += corps.get("results") or []
                adresse, params = corps.get("next"), None  # l'adresse "next" contient déjà les paramètres
                if not adresse:
                    break
        finally:
            if self._client is None:
                client.close()

        messages = [
            {
                "id_externe": m["id"],
                "canal": "texte",
                "contenu": m.get("text"),
                "survenu_le": m.get("created_on"),
                "id_personne": (m.get("contact") or {}).get("uuid"),
                "extra": {"plateforme": "rapidpro"},
            }
            for m in enregistrements
            if m.get("direction", "in") == "in" and m.get("text")
        ]
        dates = [m["survenu_le"] for m in messages if m["survenu_le"]]
        return messages, max(dates) if dates else curseur
