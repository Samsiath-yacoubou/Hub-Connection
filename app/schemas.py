from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator, model_validator

TypeSource = Literal["ligne_verte", "chatbot", "application", "plateforme_info", "reseau_social", "ambassadrice", "autre"]
ModeSource = Literal["push", "pull", "fichier", "don"]

Categorie = Literal[
    "cycle_effets_physiques",
    "corps_humeur_fertilite",
    "choix_changement_arret",
    "idees_recues_rumeurs",
    "autre",
]
CATEGORIES = Categorie.__args__


# ---------- Sources ----------

class SourceCreation(BaseModel):
    nom: str = Field(min_length=2, max_length=200)
    type: TypeSource
    mode: ModeSource
    pays: str = Field(default="BJ", min_length=2, max_length=2)
    config: dict[str, Any] = Field(
        default_factory=dict,
        description="Connecteur : url, en_tetes, chemin_liste, mapping, valeurs_par_defaut...",
    )


class SourceModification(BaseModel):
    actif: bool | None = None
    config: dict[str, Any] | None = None


class SourceSortie(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nom: str
    type: str
    mode: str
    pays: str
    actif: bool
    prefixe_cle: str | None
    config: dict[str, Any]
    curseur_synchro: str | None
    derniere_synchro: datetime | None
    cree_le: datetime


class SourceAvecCle(SourceSortie):
    cle_api: str | None = Field(None, description="Affichée une seule fois : à transmettre à la solution partenaire.")


# ---------- Messages ----------

class MessageEntrant(BaseModel):
    """Format commun : tout ce qui entre dans le hub est converti dans ce format."""

    model_config = ConfigDict(str_strip_whitespace=True)

    id_externe: str = Field(min_length=1, max_length=200, description="Identifiant du message chez la source")
    canal: Literal["texte", "audio"] = "texte"
    contenu: str | None = Field(None, max_length=20000)
    audio_url: str | None = Field(None, max_length=1000)
    langue: str | None = Field(None, max_length=20, description="Code langue si connu : fr, fon, yo, en...")
    survenu_le: datetime
    zone: str | None = Field(None, max_length=100)
    tranche_age: str | None = Field(None, max_length=20)
    methode: str | None = Field(None, max_length=50)
    id_personne: str | None = Field(None, max_length=200, description="Pseudonymisé à la réception, jamais stocké en clair")
    consentement: bool
    # Fiche d'appel (ligne verte), remplie par la conseillère
    duree_s: int | None = Field(None, ge=0, le=86400, description="Durée de l'appel en secondes")
    motif_declare: Categorie | None = Field(None, description="Préoccupation notée par la conseillère")
    issue_appel: str | None = Field(None, max_length=50, description="information, orientation, reference, rappel...")
    id_conseillere: str | None = Field(None, max_length=200, description="Pseudonymisé à la réception")
    extra: dict[str, Any] = Field(default_factory=dict)

    @field_validator("*", mode="before")
    @classmethod
    def _vide_vers_none(cls, v):
        return None if v == "" else v

    @field_validator("id_externe", "id_personne", "id_conseillere", mode="before")
    @classmethod
    def _en_texte(cls, v):
        return str(v) if isinstance(v, int) else v

    @field_validator("consentement", mode="before")
    @classmethod
    def _oui_non(cls, v):
        if isinstance(v, str) and v.strip().lower() in ("oui", "o"):
            return True
        if isinstance(v, str) and v.strip().lower() in ("non", "n"):
            return False
        return v

    @model_validator(mode="after")
    def _contenu_present(self, info: ValidationInfo):
        audio_fourni = bool(info.context and info.context.get("audio_fourni"))
        if self.canal == "texte" and not self.contenu:
            raise ValueError("un message texte doit avoir un 'contenu'")
        if self.canal == "audio" and not (self.audio_url or audio_fourni or self.extra.get("meta_media_id")):
            raise ValueError("un message audio doit avoir une 'audio_url' (ou être envoyé sur /v1/audio)")
        return self


class LotEntrant(BaseModel):
    messages: list[dict[str, Any]] = Field(
        min_length=1,
        max_length=1000,
        description="Au format commun, ou au format de la source si un mapping est configuré.",
    )


class RapportIngestion(BaseModel):
    recus: int = 0
    crees: int = 0
    doublons: int = 0
    refuses_consentement: int = 0
    erreurs: list[dict[str, Any]] = Field(default_factory=list)


class MessageSortie(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    source_id: int
    id_externe: str
    canal: str
    contenu: str | None
    audio_url: str | None
    langue: str | None
    transcription: str | None
    texte_fr: str | None
    categorie: str | None
    sous_categories: list
    classe_par: str | None
    methode: str | None
    zone: str | None
    tranche_age: str | None
    survenu_le: datetime
    recu_le: datetime
    statut: str
    erreur: str | None
    audio_disponible: bool
    duree_s: int | None
    motif_declare: str | None
    issue_appel: str | None
