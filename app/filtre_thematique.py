"""Filtre thématique : ne garder que ce qui parle de contraception, de planification familiale ou du cycle.

Utilisé pour les pages Facebook connectées et les dons d'historique des ambassadrices :
tout ce qui ne correspond pas est ignoré et n'est jamais stocké.
La même liste est envoyée à l'interface, qui filtre les dons directement dans le navigateur.
"""
import re
import unicodedata

MOTS_CLES = [
    "contracept", "planning familial", "planification familiale", "espacement des naissances", "pf",
    "pilule", "implant", "jadelle", "sterilet", "diu", "injectable", "sayana", "depo", "piqure contraceptive",
    "preservatif", "capote", "collier du cycle", "methode naturelle", "mama", "ligature",
    "pilule du lendemain", "contraception d'urgence",
    "regles", "menstru", "cycle menstruel", "saignement", "ovulation", "fertilite", "sterile", "sterilite",
    "grossesse non desiree", "tomber enceinte", "enceinte",
    "effet secondaire", "effets secondaires", "sante sexuelle", "sante reproductive",
]


def normaliser(texte: str) -> str:
    sans_accents = unicodedata.normalize("NFD", texte.lower())
    return "".join(c for c in sans_accents if unicodedata.category(c) != "Mn").replace("’", "'")


# Début de mot obligatoire ; les mots courts (diu, pf, mama...) doivent en plus être des mots entiers.
_MOTIF = re.compile("|".join(r"(?<![a-z])" + re.escape(m) + (r"(?![a-z])" if len(m) <= 4 else "") for m in MOTS_CLES))


def est_pertinent(texte: str | None) -> bool:
    return bool(texte) and bool(_MOTIF.search(normaliser(texte)))


_MOTS_FRANCAIS = {"le", "la", "les", "de", "des", "du", "est", "je", "pas", "que", "et", "un", "une", "pour", "avec", "mon", "ma"}


def semble_francais(texte: str) -> bool:
    """Heuristique simple : au moins 2 mots outils français. Les autres textes passent par l'API de langue."""
    mots = set(re.findall(r"[a-zà-ÿ']+", texte.lower()))
    return len(mots & _MOTS_FRANCAIS) >= 2
