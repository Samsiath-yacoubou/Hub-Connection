"""Espace données : téléchargement des jeux de données par les institutions, et gestion de leurs accès."""
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import parametres
from app.db import SessionLocal, get_session
from app.donnees.formats import FORMATS, Compteur, en_csv, en_json, en_xlsx, nom_fichier
from app.donnees.jeux import CATALOGUE, LICENCE, Filtres, Jeu, options_filtres, produire
from app.models import Institution, Telechargement, maintenant
from app.securite import Lecteur, admin_requis, generer_cle, hacher_cle, lecteur_donnees

router = APIRouter(prefix="/donnees", tags=["Données (institutions)"])
admin = APIRouter(prefix="/admin/institutions", tags=["Institutions (administration)"], dependencies=[Depends(admin_requis)])

Niveau = Literal["agrege", "detaille"]


# ---------- Espace données ----------

@router.get("/moi", summary="Qui suis-je (administration ou institution, niveau d'accès)")
def moi(lecteur: Lecteur = Depends(lecteur_donnees)):
    return {"role": lecteur.role, "nom": lecteur.nom, "niveau": lecteur.niveau}


def _accessible(jeu: Jeu, lecteur: Lecteur) -> bool:
    return jeu.niveau == "agrege" or lecteur.acces_detaille


@router.get("/catalogue", summary="Liste des jeux de données, avec leur dictionnaire")
def catalogue(lecteur: Lecteur = Depends(lecteur_donnees), session: Session = Depends(get_session)):
    return {
        "licence": LICENCE,
        "seuil_secret": parametres.seuil_secret,
        "formats": list(FORMATS),
        "filtres": options_filtres(session),
        "jeux": [
            {"id": j.id, "titre": j.titre, "description": j.description, "niveau": j.niveau, "usages": j.usages,
             "secret_statistique": j.secret, "accessible": _accessible(j, lecteur), "colonnes": [c.__dict__ for c in j.colonnes]}
            for j in CATALOGUE.values()
        ],
    }


def _journaliser(lecteur: Lecteur, jeu: Jeu, format_: str, filtres: Filtres, lignes: int) -> None:
    with SessionLocal() as session:
        session.add(Telechargement(institution_id=lecteur.institution_id, qui=lecteur.nom, jeu=jeu.id, format=format_,
                                   filtres=filtres.en_dict(), lignes=lignes))
        session.commit()


@router.get("/jeux/{jeu_id}", summary="Télécharger un jeu de données")
def telecharger(
    jeu_id: str,
    format: Literal["csv", "xlsx", "json"] = "csv",
    depuis: datetime | None = None,
    jusqua: datetime | None = None,
    zone: str | None = None,
    langue: str | None = None,
    categorie: str | None = None,
    lecteur: Lecteur = Depends(lecteur_donnees),
):
    jeu = CATALOGUE.get(jeu_id)
    if jeu is None:
        raise HTTPException(404, "Jeu de données inconnu")
    if not _accessible(jeu, lecteur):
        raise HTTPException(403, "Ce jeu de données demande un accès détaillé : contactez l'équipe du projet")
    if depuis and jusqua and depuis >= jusqua:
        raise HTTPException(422, "'depuis' doit précéder 'jusqua'")
    filtres = Filtres(depuis, jusqua, zone, langue, categorie)
    type_mime, extension = FORMATS[format]
    entetes = {"Content-Disposition": f'attachment; filename="{nom_fichier(jeu, extension)}"', "Cache-Control": "no-store"}
    metadonnees = {
        "jeu": jeu.id, "titre": jeu.titre, "genere_le": maintenant().isoformat(timespec="seconds"), "demande_par": lecteur.nom,
        "filtres": filtres.en_dict(), "licence": LICENCE,
        "secret_statistique": (f"effectifs de 1 à {parametres.seuil_secret - 1} masqués" if jeu.secret and parametres.seuil_secret > 1
                               else "sans objet"),
    }

    if format == "xlsx":
        with SessionLocal() as session:
            lignes = Compteur(produire(jeu, session, filtres))
            contenu = en_xlsx(jeu, lignes, metadonnees)
        _journaliser(lecteur, jeu, format, filtres, lignes.n)
        return Response(contenu, media_type=type_mime, headers=entetes)

    def flux():
        # Session propre au flux : les gros jeux sont envoyés au fil de l'eau
        with SessionLocal() as session:
            lignes = Compteur(produire(jeu, session, filtres))
            yield from (en_csv(jeu, lignes) if format == "csv" else en_json(jeu, lignes, metadonnees))
        _journaliser(lecteur, jeu, format, filtres, lignes.n)

    return StreamingResponse(flux(), media_type=type_mime, headers=entetes)


# ---------- Gestion des accès (administration) ----------

class InstitutionCreation(BaseModel):
    nom: str = Field(min_length=2, max_length=200)
    contact: str | None = Field(None, max_length=200)
    niveau: Niveau = "agrege"


class InstitutionModification(BaseModel):
    actif: bool | None = None
    niveau: Niveau | None = None


def _resume(session: Session, i: Institution) -> dict:
    stats = session.execute(
        select(func.count(Telechargement.id), func.max(Telechargement.quand)).where(Telechargement.institution_id == i.id)
    ).one()
    return {"id": i.id, "nom": i.nom, "contact": i.contact, "niveau": i.niveau, "actif": i.actif, "prefixe_cle": i.prefixe_cle,
            "dernier_acces": i.dernier_acces, "cree_le": i.cree_le, "telechargements": stats[0], "dernier_telechargement": stats[1]}


@admin.post("", status_code=201, summary="Donner un accès à une institution (la clé n'est affichée qu'une fois)")
def creer(donnees: InstitutionCreation, session: Session = Depends(get_session)):
    cle = "inst_" + generer_cle().removeprefix("hub_")
    institution = Institution(nom=donnees.nom.strip(), contact=donnees.contact, niveau=donnees.niveau,
                              cle_hash=hacher_cle(cle), prefixe_cle=cle[:12])
    session.add(institution)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(409, "Une institution porte déjà ce nom")
    return {**_resume(session, institution), "cle": cle}


@admin.get("", summary="Lister les institutions")
def lister(session: Session = Depends(get_session)):
    return [_resume(session, i) for i in session.scalars(select(Institution).order_by(Institution.nom))]


def _institution(session: Session, institution_id: int) -> Institution:
    institution = session.get(Institution, institution_id)
    if institution is None:
        raise HTTPException(404, "Institution introuvable")
    return institution


@admin.patch("/{institution_id}", summary="Activer, désactiver ou changer le niveau d'accès")
def modifier(institution_id: int, donnees: InstitutionModification, session: Session = Depends(get_session)):
    institution = _institution(session, institution_id)
    if donnees.actif is not None:
        institution.actif = donnees.actif
    if donnees.niveau is not None:
        institution.niveau = donnees.niveau
    session.commit()
    return _resume(session, institution)


@admin.post("/{institution_id}/cle", summary="Générer une nouvelle clé (l'ancienne cesse de fonctionner)")
def nouvelle_cle(institution_id: int, session: Session = Depends(get_session)):
    institution = _institution(session, institution_id)
    cle = "inst_" + generer_cle().removeprefix("hub_")
    institution.cle_hash, institution.prefixe_cle = hacher_cle(cle), cle[:12]
    session.commit()
    return {**_resume(session, institution), "cle": cle}


@admin.get("/journal", summary="Journal des téléchargements")
def journal(limite: int = Query(200, ge=1, le=2000), session: Session = Depends(get_session)):
    return [
        {"quand": t.quand, "qui": t.qui, "institution_id": t.institution_id, "jeu": t.jeu, "format": t.format,
         "filtres": t.filtres, "lignes": t.lignes}
        for t in session.scalars(select(Telechargement).order_by(Telechargement.quand.desc()).limit(limite))
    ]
