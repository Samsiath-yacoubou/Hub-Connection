"""Catalogue des jeux de données téléchargeables par les institutions.

Règles de protection appliquées à tous les jeux :
  - seuls les messages traités (traduits et classés) sont inclus ;
  - aucune donnée directement identifiante : ni numéro, ni nom, ni nom de la solution partenaire
    (seulement son type), ni identifiant de personne ;
  - jeux agrégés : secret statistique, les effectifs de 1 à (seuil - 1) sont masqués ;
  - jeu détaillé (une ligne par message) : réservé au niveau d'accès « détaillé », date arrondie au jour.
"""
import hashlib
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Callable, Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import parametres
from app.models import Message, Source
from app.schemas import CATEGORIES

LICENCE = (
    "Données issues de la plateforme de connexion des solutions d'accompagnement en planification familiale (ABMS). "
    "Usage autorisé : analyse, planification et recherche en santé publique. Interdit : toute tentative de "
    "ré-identification d'une personne, toute diffusion des données détaillées hors de l'institution autorisée. "
    "Citer la source : « Plateforme de connexion PF – ABMS », avec la date d'extraction."
)


@dataclass
class Colonne:
    nom: str
    type: str
    description: str


@dataclass
class Filtres:
    depuis: datetime | None = None
    jusqua: datetime | None = None
    zone: str | None = None
    langue: str | None = None
    categorie: str | None = None

    def conditions(self) -> list:
        c = [Message.statut == "traite", Message.categorie.is_not(None)]
        if self.depuis:
            c.append(Message.survenu_le >= self.depuis)
        if self.jusqua:
            c.append(Message.survenu_le <= self.jusqua)
        if self.zone:
            c.append(Message.zone == self.zone)
        if self.langue:
            c.append(Message.langue == self.langue)
        if self.categorie:
            c.append(Message.categorie == self.categorie)
        return c

    def en_dict(self) -> dict:
        return {k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in self.__dict__.items() if v}


@dataclass
class Jeu:
    id: str
    titre: str
    description: str
    niveau: str  # agrege | detaille
    colonnes: list[Colonne]
    produire: Callable[[Session, Filtres], Iterable[list]]
    secret: bool = False  # applique le secret statistique à la colonne « nb_messages »
    usages: list[str] = field(default_factory=list)


def _utc(d: datetime) -> datetime:
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _lundi(d: datetime) -> date:
    jour = _utc(d).date()
    return jour - timedelta(days=jour.weekday())


def _types_source(session: Session) -> dict[int, str]:
    return dict(session.execute(select(Source.id, Source.type)).all())


def _lignes(session: Session, filtres: Filtres, *colonnes):
    return session.execute(select(*colonnes).where(*filtres.conditions()).execution_options(yield_per=2000))


def appliquer_secret(lignes: Iterable[list], index_effectif: int) -> Iterable[list]:
    """Masque les petits effectifs et ajoute la colonne « secret_statistique »."""
    seuil = parametres.seuil_secret
    for ligne in lignes:
        n = ligne[index_effectif]
        masque = 0 < n < seuil
        if masque:
            ligne = [*ligne[:index_effectif], None, *ligne[index_effectif + 1:]]
        yield [*ligne, masque]


# ---------- Producteurs ----------

def _hebdo(session, filtres):
    types = _types_source(session)
    compte = Counter()
    for l in _lignes(session, filtres, Message.survenu_le, Message.zone, Message.categorie, Message.langue, Message.methode, Message.source_id):
        compte[(_lundi(l.survenu_le).isoformat(), l.zone or "", l.categorie, l.langue or "", l.methode or "", types.get(l.source_id, ""))] += 1
    for cle in sorted(compte):
        yield [*cle, compte[cle]]


def _mensuel(session, filtres):
    compte, totaux = Counter(), Counter()
    for l in _lignes(session, filtres, Message.survenu_le, Message.zone, Message.categorie):
        mois = _utc(l.survenu_le).strftime("%Y-%m")
        compte[(mois, l.zone or "", l.categorie)] += 1
        totaux[(mois, l.zone or "")] += 1
    for (mois, zone, categorie) in sorted(compte):
        n = compte[(mois, zone, categorie)]
        yield [mois, zone, categorie, n, round(100 * n / totaux[(mois, zone)], 1)]


def _signaux(session, filtres):
    from app.routes.tableau import _filtres as conditions_tableau, _signaux as calculer

    reference = _utc(filtres.jusqua) if filtres.jusqua else datetime.now(timezone.utc)
    for s in calculer(session, conditions_tableau(None, filtres.zone, filtres.langue), reference):
        if filtres.categorie and s["categorie"] != filtres.categorie:
            continue
        yield [reference.date().isoformat(), s["categorie"], s["dimension"], s["valeur"], s["recent"], s["attendu"],
               s["hausse_pct"], s["niveau"], s["nb_sources"]]


def _qualite(session, filtres):
    compte = Counter()
    for l in _lignes(session, filtres, Message.survenu_le, Message.motif_declare, Message.categorie, Message.classe_par):
        if l.motif_declare:
            compte[(_utc(l.survenu_le).strftime("%Y-%m"), l.motif_declare, l.categorie, l.classe_par or "")] += 1
    for cle in sorted(compte):
        yield [*cle, cle[1] == cle[2], compte[cle]]


def _messages(session, filtres):
    types = _types_source(session)
    sel = parametres.sel_anonymisation.encode()
    for l in _lignes(session, filtres, Message.id, Message.survenu_le, Message.zone, Message.langue, Message.canal, Message.source_id,
                     Message.categorie, Message.classe_par, Message.methode, Message.tranche_age, Message.texte_fr):
        jour = _utc(l.survenu_le).date()
        yield [
            hashlib.sha256(sel + f"message:{l.id}".encode()).hexdigest()[:16],
            jour.isoformat(),
            (jour - timedelta(days=jour.weekday())).isoformat(),
            l.zone or "", l.langue or "", l.canal, types.get(l.source_id, ""), l.categorie, l.classe_par or "",
            l.methode or "", l.tranche_age or "", l.texte_fr or "",
        ]


# ---------- Catalogue ----------

COL_CATEGORIE = Colonne("categorie", "texte", "Préoccupation : " + ", ".join(CATEGORIES))
COL_NB = Colonne("nb_messages", "entier", "Nombre de messages (vide si masqué par le secret statistique)")
COL_SECRET = Colonne("secret_statistique", "booléen", "Vrai si l'effectif, trop petit, a été masqué pour protéger les personnes")

CATALOGUE: dict[str, Jeu] = {j.id: j for j in [
    Jeu(
        "agregats_hebdomadaires",
        "Préoccupations par semaine",
        "Nombre de messages par semaine, zone, préoccupation, langue, méthode et type de solution. "
        "Le jeu de référence pour suivre les tendances fines et croiser les dimensions.",
        "agrege",
        [Colonne("semaine", "date", "Lundi de la semaine (AAAA-MM-JJ)"), Colonne("zone", "texte", "Département ou zone déclarée"),
         COL_CATEGORIE, Colonne("langue", "texte", "Code de langue (fr, fon, yo, bba, ddn…)"),
         Colonne("methode", "texte", "Méthode contraceptive citée (vide si aucune)"),
         Colonne("type_solution", "texte", "ligne_verte, chatbot, application, plateforme_info, reseau_social, ambassadrice"),
         COL_NB, COL_SECRET],
        _hebdo, secret=True,
        usages=["Suivi hebdomadaire", "Croisements zone × méthode × langue", "Tableaux de bord internes"],
    ),
    Jeu(
        "synthese_mensuelle_zones",
        "Synthèse mensuelle par zone",
        "Pour chaque mois et chaque zone : nombre de messages par préoccupation et part de chaque préoccupation. "
        "Format compact, adapté aux rapports des ministères et des bailleurs.",
        "agrege",
        [Colonne("mois", "texte", "AAAA-MM"), Colonne("zone", "texte", "Département ou zone déclarée"), COL_CATEGORIE, COL_NB,
         Colonne("part_pct", "décimal", "Part de la préoccupation parmi les messages du mois dans la zone (%)"), COL_SECRET],
        _mensuel, secret=True,
        usages=["Rapports mensuels", "Comparaison entre départements"],
    ),
    Jeu(
        "signaux_emergents",
        "Signaux émergents",
        "Hausses inhabituelles détectées : 14 derniers jours comparés aux 8 semaines précédentes, par zone, méthode et langue. "
        "Calculés à la date de fin de la période choisie.",
        "agrege",
        [Colonne("date_calcul", "date", "Date de référence du calcul"), COL_CATEGORIE,
         Colonne("dimension", "texte", "zone, methode ou langue"), Colonne("valeur", "texte", "Valeur de la dimension (ex. Borgou)"),
         Colonne("cas_14_jours", "entier", "Messages des 14 derniers jours"), Colonne("attendus", "décimal", "Moyenne attendue sur 14 jours"),
         Colonne("hausse_pct", "entier", "Hausse par rapport à l'attendu (%)"), Colonne("niveau", "texte", "surveiller, eleve, critique"),
         Colonne("nb_solutions", "entier", "Nombre de solutions où le signal apparaît")],
        _signaux,
        usages=["Alerte précoce", "Ciblage des campagnes et des formations"],
    ),
    Jeu(
        "qualite_classement",
        "Fiabilité du classement automatique",
        "Comparaison entre la préoccupation notée par les conseillères et celle attribuée automatiquement. "
        "Destiné aux professionnels de santé qui valident les catégories.",
        "agrege",
        [Colonne("mois", "texte", "AAAA-MM"), Colonne("categorie_conseillere", "texte", "Préoccupation notée par la conseillère"),
         Colonne("categorie_automatique", "texte", "Préoccupation attribuée par la plateforme"),
         Colonne("methode_classement", "texte", "api (IA) ou mots_cles (provisoire)"),
         Colonne("accord", "booléen", "Vrai si les deux préoccupations sont identiques"), COL_NB, COL_SECRET],
        _qualite, secret=True,
        usages=["Validation médicale des catégories", "Suivi de la qualité de l'IA"],
    ),
    Jeu(
        "messages_anonymises",
        "Messages anonymisés (une ligne par message)",
        "Chaque message traité, traduit en français et classé : date (au jour), zone, langue, canal, type de solution, "
        "préoccupation, méthode, tranche d'âge, texte. Numéros et e-mails sont masqués ; aucun identifiant de personne. "
        "Réservé aux institutions disposant de l'accès détaillé.",
        "detaille",
        [Colonne("identifiant", "texte", "Identifiant anonyme et stable du message"), Colonne("date", "date", "Jour du message"),
         Colonne("semaine", "date", "Lundi de la semaine"), Colonne("zone", "texte", "Département ou zone déclarée"),
         Colonne("langue", "texte", "Langue d'origine"), Colonne("canal", "texte", "texte ou audio"),
         Colonne("type_solution", "texte", "Type de solution d'origine"), COL_CATEGORIE,
         Colonne("methode_classement", "texte", "api (IA) ou mots_cles (provisoire)"),
         Colonne("methode", "texte", "Méthode contraceptive citée"), Colonne("tranche_age", "texte", "Tranche d'âge déclarée"),
         Colonne("texte_fr", "texte", "Texte traduit en français (données personnelles masquées)")],
        _messages,
        usages=["Recherche qualitative", "Analyse du discours", "Entraînement et évaluation de modèles"],
    ),
]}


def produire(jeu: Jeu, session: Session, filtres: Filtres) -> Iterable[list]:
    lignes = jeu.produire(session, filtres)
    if jeu.secret and parametres.seuil_secret > 0:
        index = [c.nom for c in jeu.colonnes].index("nb_messages")
        return appliquer_secret(lignes, index)
    if jeu.secret:
        return ([*l, False] for l in lignes)
    return lignes


def options_filtres(session: Session) -> dict:
    zones = sorted(z for (z,) in session.execute(select(Message.zone).where(Message.zone.is_not(None)).distinct()))
    langues = sorted(l for (l,) in session.execute(select(Message.langue).where(Message.langue.is_not(None)).distinct()))
    return {"zones": zones, "langues": langues, "categories": list(CATEGORIES)}
