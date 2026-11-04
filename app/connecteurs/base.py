from abc import ABC, abstractmethod
from typing import Any

from app.models import Source


class Connecteur(ABC):
    """Va chercher les données d'une solution partenaire (mode pull).

    Pour connecter un nouveau type de solution (une API particulière, un SFTP, une base de données...),
    il suffit d'écrire une sous-classe et de l'ajouter à app/connecteurs/registre.py.
    """

    def __init__(self, source: Source):
        self.source = source
        self.config: dict[str, Any] = source.config or {}

    @abstractmethod
    def recuperer(self, curseur: str | None) -> tuple[list[dict[str, Any]], str | None]:
        """Renvoie les nouveaux enregistrements depuis `curseur`, et le nouveau curseur."""
