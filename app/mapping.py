"""Conversion du format propre à chaque solution vers le format commun du hub.

Exemple de mapping dans la config d'une source :
    "mapping": {"id_externe": "id", "contenu": "message.texte", "survenu_le": "date", "zone": "user.commune"}
Chaque valeur est un chemin pointé dans l'enregistrement de la source.
"""
from typing import Any


def extraire(donnees: Any, chemin: str) -> Any:
    for morceau in chemin.split("."):
        if isinstance(donnees, dict):
            donnees = donnees.get(morceau)
        elif isinstance(donnees, list) and morceau.isdigit() and int(morceau) < len(donnees):
            donnees = donnees[int(morceau)]
        else:
            return None
    return donnees


def appliquer_mapping(enregistrement: dict[str, Any], mapping: dict[str, str] | None) -> dict[str, Any]:
    if not mapping:
        return dict(enregistrement)
    resultat = {}
    for champ_commun, chemin in mapping.items():
        valeur = extraire(enregistrement, chemin)
        if valeur is not None:
            resultat[champ_commun] = valeur
    return resultat
