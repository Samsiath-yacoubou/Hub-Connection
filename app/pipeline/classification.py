"""PRISE N°2 : API de classification (IA).

Si HUB_CLASSIFICATION_API_URL est renseignée, on l'appelle. Sinon, un classement provisoire
par mots-clés est appliqué (classe_par = "mots_cles") pour que les tableaux de bord aient
des données dès le départ. Il sera remplacé dès que l'API sera branchée.

Contrat supposé (à ajuster dans `_appeler`) :
    POST {HUB_CLASSIFICATION_API_URL}
    {"texte": "...texte en français..."}
    -> {"categorie": "cycle_effets_physiques", "sous_categories": ["saignements"], "methode": "implant"}
"""
import unicodedata

import httpx

from app.models import Message
from app.schemas import CATEGORIES

MOTS_CLES = {
    "idees_recues_rumeurs": ["on dit", "il parait", "rumeur", "c'est surement", "ca rend", "ma voisine", "cancer", "sterile a vie"],
    "cycle_effets_physiques": ["regles", "saign", "douleur", "mal de tete", "maux de tete", "nausee", "poids", "kilo", "grossi", "maigri", "fatigue", "cycle"],
    "corps_humeur_fertilite": ["acne", "bouton", "libido", "humeur", "deprim", "avoir un enfant", "avoir des enfants", "fertil", "tomber enceinte"],
    "choix_changement_arret": ["quelle methode", "choisir", "changer", "arreter", "prix", "cout", "ou trouver", "centre de sante"],
}

METHODES = {
    "implant": ["implant"],
    "pilule": ["pilule", "comprime"],
    "injectable": ["injectable", "piqure", "injection"],
    "diu": ["diu", "sterilet"],
    "preservatif": ["preservatif", "capote"],
    "collier": ["collier du cycle", "collier"],
}


def normaliser(texte: str) -> str:
    sans_accents = unicodedata.normalize("NFD", texte.lower())
    return "".join(c for c in sans_accents if unicodedata.category(c) != "Mn").replace("’", "'")


def classer_par_mots_cles(texte: str) -> tuple[str, str | None]:
    t = normaliser(texte)
    scores = {cat: sum(t.count(mot) for mot in mots) for cat, mots in MOTS_CLES.items()}
    meilleure = max(scores, key=scores.get)  # en cas d'égalité, l'ordre de MOTS_CLES décide
    categorie = meilleure if scores[meilleure] > 0 else "autre"
    methode = next((m for m, mots in METHODES.items() if any(mot in t for mot in mots)), None)
    return categorie, methode


class EtapeClassification:
    nom = "classification"

    def __init__(self, url: str | None, cle: str | None = None, client: httpx.Client | None = None, timeout_s: float = 60):
        self.url = url
        self.cle = cle
        self.client = client
        self.timeout_s = timeout_s

    @property
    def branchee(self) -> bool:
        return bool(self.url)

    def traiter(self, message: Message) -> bool:
        if not message.texte_fr:
            return False

        if self.branchee:
            resultat = self._appeler(message.texte_fr)
            categorie = resultat.get("categorie")
            if categorie not in CATEGORIES:
                raise ValueError(f"catégorie inconnue renvoyée par l'API : {categorie!r}")
            message.categorie = categorie
            message.sous_categories = resultat.get("sous_categories") or []
            message.methode = message.methode or resultat.get("methode")
            message.classe_par = "api"
        else:
            categorie, methode = classer_par_mots_cles(message.texte_fr)
            message.categorie = categorie
            message.methode = message.methode or methode
            message.classe_par = "mots_cles"
        return True

    def _appeler(self, texte: str) -> dict:
        en_tetes = {"Authorization": f"Bearer {self.cle}"} if self.cle else {}
        client = self.client or httpx.Client(timeout=self.timeout_s)
        try:
            reponse = client.post(self.url, json={"texte": texte}, headers=en_tetes)
            reponse.raise_for_status()
            return reponse.json()
        finally:
            if self.client is None:
                client.close()
