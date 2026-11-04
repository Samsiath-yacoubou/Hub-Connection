"""Tableau de bord : tout ce dont l'interface a besoin, calculé en une seule requête."""
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import parametres
from app.db import get_session
from app.models import Message, Source
from app.schemas import CATEGORIES
from app.securite import Lecteur, lecteur_donnees

# Accessible à l'administration et aux institutions (en lecture seule, sans le détail des partenaires)
router = APIRouter(tags=["Tableau de bord"])

LANGUES_FRANCAISES = {"fr"}
EFFETS_SECONDAIRES = {"cycle_effets_physiques", "corps_humeur_fertilite"}

# Signaux émergents : on compare les 14 derniers jours à la moyenne des 8 semaines précédentes.
FENETRE_RECENTE = timedelta(days=14)
FENETRE_REFERENCE = timedelta(days=56)
SEUIL_VOLUME = 5          # pas d'alerte en dessous de 5 cas récents
SEUIL_HAUSSE = 1.5        # au moins +50 % par rapport à la référence


def _utc(d: datetime) -> datetime:
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _debut_tranche(d: datetime, pas: str) -> date:
    jour = d.date()
    if pas == "semaine":
        return jour - timedelta(days=jour.weekday())
    if pas == "mois":
        return jour.replace(day=1)
    return jour


def _tranche_suivante(t: date, pas: str) -> date:
    if pas == "jour":
        return t + timedelta(days=1)
    if pas == "semaine":
        return t + timedelta(days=7)
    return (t.replace(day=28) + timedelta(days=4)).replace(day=1)


def _tranches(depuis: datetime, jusqua: datetime, pas: str) -> list[date]:
    tranches, courant = [], _debut_tranche(depuis, pas)
    fin = jusqua.date()
    while courant <= fin:
        tranches.append(courant)
        courant = _tranche_suivante(courant, pas)
    return tranches


def _filtres(source_id, zone, langue):
    conditions = []
    if source_id is not None:
        conditions.append(Message.source_id == source_id)
    if zone:
        conditions.append(Message.zone == zone)
    if langue:
        conditions.append(Message.langue == langue)
    return conditions


def _compter(lignes, attribut) -> list[dict]:
    compte = Counter(getattr(l, attribut) for l in lignes)
    return [{"cle": k, "valeur": n} for k, n in compte.most_common()]


def _croiser(lignes, ligne_attr: str, colonne_attr: str, max_colonnes: int = 12) -> dict:
    """Tableau croisé catégorie × autre dimension (seulement les messages classés)."""
    classes = [l for l in lignes if l.categorie and getattr(l, colonne_attr)]
    totaux = Counter(getattr(l, colonne_attr) for l in classes)
    colonnes = [c for c, _ in totaux.most_common(max_colonnes)]
    valeurs = defaultdict(int)
    for l in classes:
        valeurs[(getattr(l, ligne_attr), getattr(l, colonne_attr))] += 1
    return {
        "lignes": list(CATEGORIES),
        "colonnes": colonnes,
        "valeurs": [[valeurs[(ligne, col)] for col in colonnes] for ligne in CATEGORIES],
    }


def _signaux(session: Session, conditions, reference: datetime) -> list[dict]:
    debut_recent = reference - FENETRE_RECENTE
    debut_ref = debut_recent - FENETRE_REFERENCE
    lignes = session.execute(
        select(Message.survenu_le, Message.categorie, Message.zone, Message.methode, Message.langue, Message.source_id).where(
            *conditions, Message.categorie.is_not(None), Message.survenu_le >= debut_ref, Message.survenu_le <= reference
        )
    ).all()

    recents, references, sources = Counter(), Counter(), defaultdict(Counter)
    for l in lignes:
        quand = _utc(l.survenu_le)
        for dimension in ("zone", "methode", "langue"):
            valeur = getattr(l, dimension)
            if not valeur:
                continue
            cle = (l.categorie, dimension, valeur)
            if quand >= debut_recent:
                recents[cle] += 1
                sources[cle][l.source_id] += 1
            else:
                references[cle] += 1

    periodes_ref = FENETRE_REFERENCE / FENETRE_RECENTE  # 4 fenêtres de 14 jours
    signaux = []
    for cle, recent in recents.items():
        attendu = references[cle] / periodes_ref
        ratio = recent / max(attendu, 1.0)
        if recent < SEUIL_VOLUME or ratio < SEUIL_HAUSSE:
            continue
        categorie, dimension, valeur = cle
        par_source = sources[cle]
        signaux.append({
            "categorie": categorie,
            "dimension": dimension,
            "valeur": valeur,
            "recent": recent,
            "attendu": round(attendu, 1),
            "hausse_pct": round((recent / attendu - 1) * 100) if attendu else None,
            "niveau": "critique" if ratio >= 3 else "eleve" if ratio >= 2 else "surveiller",
            "nb_sources": len(par_source),
            "max_par_source": max(par_source.values()),
        })
    signaux.sort(key=lambda s: (s["recent"] / max(s["attendu"], 1.0)) * s["recent"], reverse=True)
    return signaux[:10]


@router.get("/donnees/tableau-de-bord", summary="Toutes les données du tableau de bord, filtrées")
@router.get("/admin/tableau-de-bord", include_in_schema=False)
def tableau_de_bord(
    depuis: datetime | None = None,
    jusqua: datetime | None = None,
    source_id: int | None = None,
    zone: str | None = None,
    langue: str | None = None,
    pas: Literal["jour", "semaine", "mois"] | None = None,
    lecteur: Lecteur = Depends(lecteur_donnees),
    session: Session = Depends(get_session),
):
    jusqua = _utc(jusqua) if jusqua else datetime.now(timezone.utc)
    depuis = _utc(depuis) if depuis else jusqua - timedelta(days=90)
    if depuis >= jusqua:
        raise HTTPException(422, "'depuis' doit précéder 'jusqua'")
    duree = jusqua - depuis
    pas = pas or ("jour" if duree <= timedelta(days=31) else "semaine" if duree <= timedelta(days=200) else "mois")

    conditions = _filtres(source_id, zone, langue)
    lignes = session.execute(
        select(
            Message.survenu_le, Message.categorie, Message.langue, Message.zone, Message.methode, Message.source_id,
            Message.tranche_age, Message.canal, Message.statut, Message.personne_hash, Message.motif_declare,
        ).where(*conditions, Message.survenu_le >= depuis, Message.survenu_le <= jusqua)
    ).all()
    precedent = session.scalar(
        select(func.count(Message.id)).where(*conditions, Message.survenu_le >= depuis - duree, Message.survenu_le < depuis)
    )

    sources = session.scalars(select(Source).order_by(Source.id)).all()
    type_source = {s.id: s.type for s in sources}
    nom_source = {s.id: s.nom for s in sources}

    total = len(lignes)
    classes = [l for l in lignes if l.categorie]
    par_categorie = Counter(l.categorie for l in classes)

    # Évolution : nombre de messages par tranche de temps et par catégorie
    tranches = _tranches(depuis, jusqua, pas)
    # Une tranche est "partielle" si la période choisie ne la couvre pas entièrement (début coupé ou tranche en cours)
    evolution = {
        t: {
            "periode": t.isoformat(),
            "partielle": t < depuis.date() or _tranche_suivante(t, pas) > jusqua.date(),
            "total": 0,
            **{c: 0 for c in CATEGORIES},
        }
        for t in tranches
    }
    for l in lignes:
        t = _debut_tranche(_utc(l.survenu_le), pas)
        if t in evolution:
            evolution[t]["total"] += 1
            if l.categorie:
                evolution[t][l.categorie] += 1

    # Santé des connecteurs
    il_y_a_7j = datetime.now(timezone.utc) - timedelta(days=7)
    activite = {
        sid: (n7, dernier)
        for sid, n7, dernier in session.execute(
            select(
                Message.source_id,
                func.count(Message.id).filter(Message.recu_le >= il_y_a_7j),
                func.max(Message.recu_le),
            ).group_by(Message.source_id)
        ).all()
    }
    par_source_periode = Counter(l.source_id for l in lignes)

    derniers = session.execute(
        select(Message.id, Message.survenu_le, Message.texte_fr, Message.categorie, Message.langue, Message.zone, Message.source_id)
        .where(*conditions, Message.statut == "traite", Message.texte_fr.is_not(None))
        .order_by(Message.survenu_le.desc())
        .limit(8)
    ).all()

    # Fiabilité du classement : comparaison avec la préoccupation notée par les conseillères
    valides = [l for l in lignes if l.motif_declare and l.categorie]
    accords = sum(1 for l in valides if l.motif_declare == l.categorie)

    def part(n):
        return round(100 * n / total, 1) if total else 0.0

    # Les institutions ne voient ni le nom des solutions partenaires ni (au niveau agrégé) le texte des messages
    admin = lecteur.role == "admin"
    if not admin and source_id is not None:
        raise HTTPException(403, "Le filtre par solution est réservé à l'équipe du projet")
    return {
        "lecteur": {"role": lecteur.role, "nom": lecteur.nom, "niveau": lecteur.niveau},
        "prises": {"langue": bool(parametres.langue_api_url), "classification": bool(parametres.classification_api_url)},
        "periode": {"depuis": depuis, "jusqua": jusqua, "pas": pas},
        "indicateurs": {
            "total": total,
            "total_precedent": precedent,
            "variation_pct": round((total / precedent - 1) * 100, 1) if precedent else None,
            "part_langues_locales": part(sum(1 for l in lignes if l.langue and l.langue not in LANGUES_FRANCAISES)),
            "part_audio": part(sum(1 for l in lignes if l.canal == "audio")),
            "part_effets_secondaires": round(100 * sum(par_categorie[c] for c in EFFETS_SECONDAIRES) / len(classes), 1) if classes else 0.0,
            "rumeurs": par_categorie["idees_recues_rumeurs"],
            "en_attente": sum(1 for l in lignes if l.statut in ("en_attente", "recu", "erreur")),
            "personnes": len({l.personne_hash for l in lignes if l.personne_hash}),
            "sources_actives": len(par_source_periode),
            "sources_total": len(sources),
            "zones": len({l.zone for l in lignes if l.zone}),
            "langues": len({l.langue for l in lignes if l.langue}),
            "validation_total": len(valides),
            "validation_accord_pct": round(100 * accords / len(valides), 1) if valides else None,
        },
        "evolution": list(evolution.values()),
        "repartitions": {
            "categorie": [{"cle": c, "valeur": par_categorie[c]} for c in CATEGORIES],
            "langue": _compter(lignes, "langue"),
            "zone": _compter(lignes, "zone"),
            "methode": _compter([l for l in lignes if l.methode], "methode"),
            "tranche_age": _compter([l for l in lignes if l.tranche_age], "tranche_age"),
            "canal": _compter(lignes, "canal"),
            "type_source": [{"cle": k, "valeur": n} for k, n in Counter(type_source.get(l.source_id) for l in lignes).most_common()],
        },
        "croisements": {
            "zone": _croiser(lignes, "categorie", "zone"),
            "methode": _croiser(lignes, "categorie", "methode"),
            "langue": _croiser(lignes, "categorie", "langue"),
        },
        "signaux": _signaux(session, conditions, jusqua),
        "sources": [] if not admin else [
            {
                "id": s.id,
                "nom": s.nom,
                "type": s.type,
                "mode": s.mode,
                "actif": s.actif,
                "messages_periode": par_source_periode.get(s.id, 0),
                "messages_7j": activite.get(s.id, (0, None))[0],
                "dernier_message": activite.get(s.id, (0, None))[1],
                "derniere_synchro": s.derniere_synchro,
            }
            for s in sources
        ],
        "derniers_messages": [] if not lecteur.acces_detaille else [
            {
                "id": m.id, "survenu_le": m.survenu_le, "texte_fr": m.texte_fr, "categorie": m.categorie,
                "langue": m.langue, "zone": m.zone,
                "source": nom_source.get(m.source_id) if admin else type_source.get(m.source_id),
            }
            for m in derniers
        ],
        "filtres_disponibles": {
            "zones": sorted(z for (z,) in session.execute(select(Message.zone).where(Message.zone.is_not(None)).distinct())),
            "langues": sorted(l for (l,) in session.execute(select(Message.langue).where(Message.langue.is_not(None)).distinct())),
            "sources": [{"id": s.id, "nom": s.nom} for s in sources] if admin else [],
        },
    }
