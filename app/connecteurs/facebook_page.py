"""Connecteur page Facebook : lit les commentaires publics laissés sous les publications d'une page
dont la propriétaire (une ambassadrice) a donné son accord via la connexion officielle Facebook.

Seuls les commentaires qui parlent de contraception sont gardés (filtre thématique) ; l'auteur est
pseudonymisé et son nom n'est jamais stocké.

Config de la source (remplie automatiquement à la connexion) :
{"connecteur": "facebook_page", "page_id": "...", "page_nom": "...", "jeton_chiffre": "...", "ambassadrice_id": 1}
"""
from datetime import datetime, timezone

import httpx

from app.chiffrement import dechiffrer_texte
from app.config import parametres
from app.connecteurs.base import Connecteur
from app.filtre_thematique import est_pertinent, semble_francais

PAGES_MAX = 10


class ConnecteurFacebookPage(Connecteur):
    def __init__(self, source, client: httpx.Client | None = None):
        super().__init__(source)
        self._client = client

    def recuperer(self, curseur):
        page_id, jeton_chiffre = self.config.get("page_id"), self.config.get("jeton_chiffre")
        if not page_id or not jeton_chiffre:
            raise ValueError("page Facebook non connectée (page_id ou jeton manquant)")
        params = {
            "access_token": dechiffrer_texte(jeton_chiffre),
            "fields": "id,created_time,comments.limit(100){id,message,created_time,from}",
            "limit": 50,
        }
        if curseur:
            params["since"] = curseur
        adresse = f"https://graph.facebook.com/{parametres.meta_graph_version}/{page_id}/feed"
        publications = []
        client = self._client or httpx.Client(timeout=30)
        try:
            for _ in range(PAGES_MAX):
                reponse = client.get(adresse, params=params)
                if reponse.status_code in (400, 401, 403):
                    erreur = (reponse.json().get("error") or {}).get("message", "")
                    raise ValueError(f"Facebook refuse l'accès (connexion à refaire ?) : {erreur}")
                reponse.raise_for_status()
                corps = reponse.json()
                publications += corps.get("data") or []
                adresse = (corps.get("paging") or {}).get("next")
                params = None
                if not adresse:
                    break
        finally:
            if self._client is None:
                client.close()

        messages, plus_recent = [], int(curseur) if curseur else 0
        for publication in publications:
            for commentaire in (publication.get("comments") or {}).get("data") or []:
                date = datetime.fromisoformat(commentaire["created_time"].replace("+0000", "+00:00"))
                plus_recent = max(plus_recent, int(date.timestamp()))
                texte = commentaire.get("message")
                if not est_pertinent(texte):
                    continue  # hors sujet : ignoré, jamais stocké
                messages.append({
                    "id_externe": commentaire["id"],
                    "canal": "texte",
                    "contenu": texte,
                    "langue": "fr" if semble_francais(texte) else None,
                    "survenu_le": date.astimezone(timezone.utc).isoformat(),
                    "id_personne": (commentaire.get("from") or {}).get("id"),
                    "consentement": True,  # commentaire public, page connectée avec l'accord de sa propriétaire
                    "extra": {"plateforme": "facebook", "type_activite": "commentaire_page", "publication": publication.get("id")},
                })
        return messages, str(plus_recent) if plus_recent else curseur
