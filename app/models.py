from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def maintenant() -> datetime:
    return datetime.now(timezone.utc)


class Source(Base):
    """Une solution connectée : ligne verte, chatbot, application, plateforme d'information..."""

    __tablename__ = "sources"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    nom: Mapped[str] = mapped_column(String(200), unique=True)
    type: Mapped[str] = mapped_column(String(50))
    mode: Mapped[str] = mapped_column(String(20))  # push | pull | fichier
    pays: Mapped[str] = mapped_column(String(2), default="BJ")
    actif: Mapped[bool] = mapped_column(Boolean, default=True)
    cle_hash: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)
    prefixe_cle: Mapped[str | None] = mapped_column(String(12), nullable=True)
    # Paramètres du connecteur : url, en-têtes, mapping des champs, valeurs par défaut...
    config: Mapped[dict] = mapped_column(JSON, default=dict)
    curseur_synchro: Mapped[str | None] = mapped_column(String(200), nullable=True)
    derniere_synchro: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=maintenant)

    messages: Mapped[list["Message"]] = relationship(back_populates="source")


class Message(Base):
    """Un échange reçu d'une source, au format commun du hub."""

    __tablename__ = "messages"
    __table_args__ = (UniqueConstraint("source_id", "id_externe", name="uq_message_source"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id"), index=True)
    id_externe: Mapped[str] = mapped_column(String(200))
    canal: Mapped[str] = mapped_column(String(10), default="texte")  # texte | audio
    contenu: Mapped[str | None] = mapped_column(Text, nullable=True)  # texte d'origine, anonymisé
    audio_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    audio_chemin: Mapped[str | None] = mapped_column(String(200), nullable=True)  # fichier chiffré dans le stockage du hub
    langue: Mapped[str | None] = mapped_column(String(20), nullable=True, index=True)
    transcription: Mapped[str | None] = mapped_column(Text, nullable=True)
    texte_fr: Mapped[str | None] = mapped_column(Text, nullable=True)
    categorie: Mapped[str | None] = mapped_column(String(50), nullable=True, index=True)
    sous_categories: Mapped[list] = mapped_column(JSON, default=list)
    classe_par: Mapped[str | None] = mapped_column(String(30), nullable=True)  # api | mots_cles
    methode: Mapped[str | None] = mapped_column(String(50), nullable=True)
    zone: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    tranche_age: Mapped[str | None] = mapped_column(String(20), nullable=True)
    personne_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # Fiche d'appel (ligne verte) : renseignée par la conseillère
    duree_s: Mapped[int | None] = mapped_column(Integer, nullable=True)
    motif_declare: Mapped[str | None] = mapped_column(String(50), nullable=True)  # catégorie choisie par la conseillère
    issue_appel: Mapped[str | None] = mapped_column(String(50), nullable=True)
    conseillere_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    survenu_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    recu_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=maintenant)
    traite_le: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # recu | en_attente (une prise n'est pas encore branchée) | traite | erreur
    statut: Mapped[str] = mapped_column(String(20), default="recu", index=True)
    erreur: Mapped[str | None] = mapped_column(Text, nullable=True)
    extra: Mapped[dict] = mapped_column(JSON, default=dict)

    source: Mapped[Source] = relationship(back_populates="messages")

    @property
    def audio_disponible(self) -> bool:
        return bool(self.audio_chemin)


class Ambassadrice(Base):
    """Personne de confiance (militante, relais communautaire) qui accepte de partager une partie de son activité."""

    __tablename__ = "ambassadrices"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    nom_usage: Mapped[str] = mapped_column(String(120))  # nom choisi par l'administrateur, pas forcément le vrai nom
    organisation: Mapped[str | None] = mapped_column(String(200), nullable=True)
    jeton_hash: Mapped[str] = mapped_column(String(64), unique=True)  # lien d'invitation personnel
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id"))
    # invitee | active | retiree
    statut: Mapped[str] = mapped_column(String(20), default="invitee")
    consentement_le: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    consentement_version: Mapped[str | None] = mapped_column(String(20), nullable=True)
    retiree_le: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=maintenant)

    source: Mapped[Source] = relationship()


class Institution(Base):
    """Organisation autorisée à consulter le tableau de bord et à télécharger les jeux de données."""

    __tablename__ = "institutions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    nom: Mapped[str] = mapped_column(String(200), unique=True)
    contact: Mapped[str | None] = mapped_column(String(200), nullable=True)
    # agrege : statistiques agrégées seulement · detaille : aussi les messages anonymisés, un par ligne
    niveau: Mapped[str] = mapped_column(String(20), default="agrege")
    cle_hash: Mapped[str] = mapped_column(String(64), unique=True)
    prefixe_cle: Mapped[str] = mapped_column(String(12))
    actif: Mapped[bool] = mapped_column(Boolean, default=True)
    dernier_acces: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=maintenant)


class Telechargement(Base):
    """Journal : qui a téléchargé quel jeu de données, quand, avec quels filtres."""

    __tablename__ = "telechargements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    quand: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=maintenant, index=True)
    institution_id: Mapped[int | None] = mapped_column(ForeignKey("institutions.id"), nullable=True)  # vide = administration
    qui: Mapped[str] = mapped_column(String(200))
    jeu: Mapped[str] = mapped_column(String(60))
    format: Mapped[str] = mapped_column(String(10))
    filtres: Mapped[dict] = mapped_column(JSON, default=dict)
    lignes: Mapped[int] = mapped_column(Integer, default=0)
