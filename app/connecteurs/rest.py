"""Connecteur générique pour toute solution qui expose une API REST/JSON.

Config de la source (exemple) :
{
  "connecteur": "rest",
  "url": "https://api.chatbot-partenaire.bj/conversations",
  "en_tetes": {"Authorization": "Bearer ${CHATBOT_TOKEN}"},   # ${VAR} = lu dans l'environnement
  "parametre_curseur": "depuis",       # paramètre d'URL pour ne demander que les nouveautés
  "chemin_liste": "data",              # où se trouve la liste dans la réponse JSON
  "champ_curseur": "date",             # champ des enregistrements qui sert de curseur
  "mapping": {...}
}
"""
import os
from typing import Any

import httpx

from app.connecteurs.base import Connecteur
from app.mapping import extraire


class ConnecteurRest(Connecteur):
    def __init__(self, source, client: httpx.Client | None = None):
        super().__init__(source)
        self._client = client

    def _en_tetes(self) -> dict[str, str]:
        # Les secrets restent dans les variables d'environnement, pas dans la base.
        return {k: os.path.expandvars(str(v)) for k, v in (self.config.get("en_tetes") or {}).items()}

    def recuperer(self, curseur):
        url = self.config.get("url")
        if not url:
            raise ValueError("config 'url' manquante pour le connecteur rest")

        params = dict(self.config.get("parametres") or {})
        if curseur and self.config.get("parametre_curseur"):
            params[self.config["parametre_curseur"]] = curseur

        client = self._client or httpx.Client(timeout=self.config.get("timeout_s", 30))
        try:
            reponse = client.get(url, params=params, headers=self._en_tetes())
            reponse.raise_for_status()
            corps = reponse.json()
        finally:
            if self._client is None:
                client.close()

        chemin = self.config.get("chemin_liste")
        enregistrements: Any = extraire(corps, chemin) if chemin else corps
        if not isinstance(enregistrements, list):
            raise ValueError("la réponse de la source ne contient pas de liste d'enregistrements")

        champ = self.config.get("champ_curseur")
        valeurs = [extraire(e, champ) for e in enregistrements if isinstance(e, dict)] if champ else []
        valeurs = [v for v in valeurs if v is not None]
        nouveau_curseur = str(max(valeurs)) if valeurs else curseur
        return enregistrements, nouveau_curseur
