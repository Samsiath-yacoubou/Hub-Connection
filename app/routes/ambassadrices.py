"""Programme Ambassadrices : des personnes de confiance partagent volontairement une partie de leur activité.

Deux façons de participer, toujours après consentement explicite et révocable :
  A. connecter ses pages Facebook (connexion officielle Facebook, le hub ne voit jamais le mot de passe) ;
  B. donner une partie de son historique : elle télécharge elle-même ses données Facebook, l'interface
     les filtre DANS SON NAVIGATEUR et seuls les éléments liés à la contraception sont envoyés.
"""
import hashlib
import json
import secrets
from datetime import datetime, timezone
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.chiffrement import chiffrer_texte, dechiffrer_texte
from app.config import parametres
from app.db import get_session
from app.filtre_thematique import MOTS_CLES, est_pertinent, semble_francais
from app.ingestion import ingerer
from app.models import Ambassadrice, Message, Source, maintenant
from app.pipeline.executeur import traiter_ids
from app.schemas import RapportIngestion
from app.securite import admin_requis, hacher_cle
from app.stockage import supprimer_audio

VERSION_CONSENTEMENT = "1.0"
PERMISSIONS_FACEBOOK = "pages_show_list,pages_read_engagement,pages_read_user_content"
DUREE_LIEN_FACEBOOK_S = 15 * 60

admin = APIRouter(prefix="/admin/ambassadrices", tags=["Ambassadrices (administration)"], dependencies=[Depends(admin_requis)])
public = APIRouter(tags=["Ambassadrices (espace personnel)"])


# ---------- Schémas ----------

class InvitationCreation(BaseModel):
    nom_usage: str = Field(min_length=2, max_length=120, description="Nom affiché (pas forcément le vrai nom)")
    organisation: str | None = Field(None, max_length=200)


class Consentement(BaseModel):
    accepte: bool
    version: str


class ElementDon(BaseModel):
    texte: str = Field(min_length=3, max_length=5000)
    date: datetime
    type: str = Field(max_length=50, description="publication, commentaire, recherche, enregistrement...")


class Don(BaseModel):
    elements: list[ElementDon] = Field(min_length=1, max_length=5000)


# ---------- Outils ----------

def _lien(jeton: str) -> str:
    return f"{parametres.url_interface}/#/ambassadrice/{jeton}"


def _par_jeton(session: Session, jeton: str) -> Ambassadrice:
    ambassadrice = session.scalar(select(Ambassadrice).where(Ambassadrice.jeton_hash == hacher_cle(jeton)))
    if ambassadrice is None or ambassadrice.statut == "retiree":
        raise HTTPException(404, "Lien invalide ou participation retirée")
    return ambassadrice


def _pages(session: Session, ambassadrice: Ambassadrice) -> list[Source]:
    return [
        s for s in session.scalars(select(Source).where(Source.type == "reseau_social", Source.mode == "pull"))
        if (s.config or {}).get("ambassadrice_id") == ambassadrice.id
    ]


def _sources_ids(session: Session, ambassadrice: Ambassadrice) -> list[int]:
    return [ambassadrice.source_id] + [p.id for p in _pages(session, ambassadrice)]


def _resume(session: Session, ambassadrice: Ambassadrice) -> dict:
    ids = _sources_ids(session, ambassadrice)
    return {
        "id": ambassadrice.id,
        "nom_usage": ambassadrice.nom_usage,
        "organisation": ambassadrice.organisation,
        "statut": ambassadrice.statut,
        "consentement_le": ambassadrice.consentement_le,
        "retiree_le": ambassadrice.retiree_le,
        "cree_le": ambassadrice.cree_le,
        "pages": [{"id": p.id, "nom": p.config.get("page_nom"), "actif": p.actif, "derniere_synchro": p.derniere_synchro}
                  for p in _pages(session, ambassadrice)],
        "elements_donnes": session.scalar(select(func.count(Message.id)).where(Message.source_id == ambassadrice.source_id)),
        "messages_total": session.scalar(select(func.count(Message.id)).where(Message.source_id.in_(ids))),
    }


def _retirer(session: Session, ambassadrice: Ambassadrice) -> int:
    """Supprime toutes ses données et déconnecte ses pages. Irréversible."""
    ids = _sources_ids(session, ambassadrice)
    for chemin in session.scalars(select(Message.audio_chemin).where(Message.source_id.in_(ids), Message.audio_chemin.is_not(None))):
        supprimer_audio(chemin)
    supprimes = session.execute(delete(Message).where(Message.source_id.in_(ids))).rowcount
    for page in _pages(session, ambassadrice):
        session.delete(page)
    ambassadrice.source.actif = False
    ambassadrice.statut = "retiree"
    ambassadrice.retiree_le = maintenant()
    session.commit()
    return supprimes


# ---------- Administration ----------

@admin.post("", status_code=201, summary="Inviter une ambassadrice (renvoie son lien personnel, affiché une seule fois)")
def inviter(donnees: InvitationCreation, session: Session = Depends(get_session)):
    jeton = secrets.token_urlsafe(32)
    source = Source(
        nom=f"Ambassadrice · {donnees.nom_usage} · {secrets.token_hex(3)}",
        type="ambassadrice",
        mode="don",
        config={"valeurs_par_defaut": {"consentement": True}},
    )
    session.add(source)
    session.flush()
    ambassadrice = Ambassadrice(nom_usage=donnees.nom_usage, organisation=donnees.organisation,
                                jeton_hash=hacher_cle(jeton), source_id=source.id)
    session.add(ambassadrice)
    session.commit()
    return {**_resume(session, ambassadrice), "lien": _lien(jeton)}


@admin.get("", summary="Lister les ambassadrices")
def lister(session: Session = Depends(get_session)):
    return [_resume(session, a) for a in session.scalars(select(Ambassadrice).order_by(Ambassadrice.id.desc()))]


@admin.post("/{ambassadrice_id}/lien", summary="Générer un nouveau lien (l'ancien ne fonctionne plus)")
def nouveau_lien(ambassadrice_id: int, session: Session = Depends(get_session)):
    ambassadrice = session.get(Ambassadrice, ambassadrice_id)
    if ambassadrice is None or ambassadrice.statut == "retiree":
        raise HTTPException(404, "Ambassadrice introuvable ou retirée")
    jeton = secrets.token_urlsafe(32)
    ambassadrice.jeton_hash = hacher_cle(jeton)
    session.commit()
    return {"lien": _lien(jeton)}


@admin.delete("/{ambassadrice_id}", summary="Retirer une ambassadrice et supprimer toutes ses données")
def retirer_admin(ambassadrice_id: int, session: Session = Depends(get_session)):
    ambassadrice = session.get(Ambassadrice, ambassadrice_id)
    if ambassadrice is None:
        raise HTTPException(404, "Ambassadrice introuvable")
    if ambassadrice.statut == "retiree":
        return {"messages_supprimes": 0}
    return {"messages_supprimes": _retirer(session, ambassadrice)}


# ---------- Espace personnel (accès par le lien) ----------

@public.get("/ambassadrices/filtre", summary="Mots-clés utilisés pour filtrer les dons (dans le navigateur)")
def filtre():
    return {"mots_cles": MOTS_CLES, "longueur_mot_entier": 4}


@public.get("/ambassadrices/{jeton}", summary="Mon espace ambassadrice")
def mon_espace(jeton: str, session: Session = Depends(get_session)):
    ambassadrice = _par_jeton(session, jeton)
    return {
        **_resume(session, ambassadrice),
        "version_consentement": VERSION_CONSENTEMENT,
        "facebook_disponible": bool(parametres.meta_app_id and parametres.meta_app_secret),
    }


@public.post("/ambassadrices/{jeton}/consentement", summary="Donner (ou refuser) mon consentement")
def consentir(jeton: str, donnees: Consentement, session: Session = Depends(get_session)):
    ambassadrice = _par_jeton(session, jeton)
    if donnees.version != VERSION_CONSENTEMENT:
        raise HTTPException(409, "Le texte de consentement a changé : rechargez la page")
    if not donnees.accepte:
        raise HTTPException(400, "Sans consentement, aucune donnée n'est collectée")
    ambassadrice.statut = "active"
    ambassadrice.consentement_le = maintenant()
    ambassadrice.consentement_version = VERSION_CONSENTEMENT
    session.commit()
    return _resume(session, ambassadrice)


def _consentement_requis(ambassadrice: Ambassadrice) -> None:
    if ambassadrice.statut != "active":
        raise HTTPException(403, "Donnez d'abord votre consentement")


@public.post("/ambassadrices/{jeton}/don", response_model=RapportIngestion, summary="Envoyer les éléments choisis de mon historique")
def donner(jeton: str, don: Don, taches: BackgroundTasks, session: Session = Depends(get_session)):
    ambassadrice = _par_jeton(session, jeton)
    _consentement_requis(ambassadrice)
    enregistrements, hors_sujet = [], 0
    for element in don.elements:
        if not est_pertinent(element.texte):  # double contrôle : le navigateur a déjà filtré
            hors_sujet += 1
            continue
        empreinte = hashlib.sha256(f"{element.type}|{element.date.isoformat()}|{element.texte}".encode()).hexdigest()[:40]
        enregistrements.append({
            "id_externe": empreinte,
            "canal": "texte",
            "contenu": element.texte,
            "langue": "fr" if semble_francais(element.texte) else None,
            "survenu_le": element.date.isoformat(),
            "consentement": True,
            "extra": {"plateforme": "facebook", "type_activite": element.type, "don": True},
        })
    source = ambassadrice.source
    rapport, nouveaux = ingerer(session, source, enregistrements) if enregistrements else (RapportIngestion(), [])
    rapport.recus = len(don.elements)
    if hors_sujet:
        rapport.erreurs.append({"index": -1, "detail": f"{hors_sujet} élément(s) hors sujet ignoré(s)"})
    taches.add_task(traiter_ids, nouveaux)
    return rapport


@public.delete("/ambassadrices/{jeton}", summary="Retirer ma participation et supprimer toutes mes données")
def retirer(jeton: str, session: Session = Depends(get_session)):
    return {"messages_supprimes": _retirer(session, _par_jeton(session, jeton))}


# ---------- Connexion Facebook (OAuth officiel) ----------

def _redirection_facebook() -> str:
    return f"{parametres.url_publique}/oauth/facebook/retour"


@public.get("/ambassadrices/{jeton}/facebook", summary="Obtenir le lien de connexion Facebook")
def lien_facebook(jeton: str, session: Session = Depends(get_session)):
    ambassadrice = _par_jeton(session, jeton)
    _consentement_requis(ambassadrice)
    if not (parametres.meta_app_id and parametres.meta_app_secret):
        raise HTTPException(503, "La connexion Facebook n'est pas encore configurée (META_APP_ID / META_APP_SECRET)")
    # L'état est chiffré et expire après 15 minutes : il ramène vers la bonne ambassadrice sans exposer son jeton.
    etat = chiffrer_texte(json.dumps({"id": ambassadrice.id, "jeton": jeton}))
    params = {
        "client_id": parametres.meta_app_id,
        "redirect_uri": _redirection_facebook(),
        "state": etat,
        "scope": PERMISSIONS_FACEBOOK,
        "response_type": "code",
    }
    return {"url": f"https://www.facebook.com/{parametres.meta_graph_version}/dialog/oauth?{urlencode(params)}"}


def _graph(client: httpx.Client, chemin: str, **params) -> dict:
    reponse = client.get(f"https://graph.facebook.com/{parametres.meta_graph_version}/{chemin}", params=params)
    if reponse.status_code != 200:
        message = (reponse.json().get("error") or {}).get("message", reponse.text[:200])
        raise HTTPException(502, f"Facebook a refusé la demande : {message}")
    return reponse.json()


def connecter_pages(session: Session, ambassadrice: Ambassadrice, code: str, client: httpx.Client) -> int:
    """Échange le code contre des jetons de page et crée une source par page. Renvoie le nombre de pages."""
    courte = _graph(client, "oauth/access_token", client_id=parametres.meta_app_id, client_secret=parametres.meta_app_secret,
                    redirect_uri=_redirection_facebook(), code=code)
    longue = _graph(client, "oauth/access_token", grant_type="fb_exchange_token", client_id=parametres.meta_app_id,
                    client_secret=parametres.meta_app_secret, fb_exchange_token=courte["access_token"])
    pages = _graph(client, "me/accounts", fields="id,name,access_token", access_token=longue["access_token"]).get("data") or []

    existantes = {p.config.get("page_id"): p for p in _pages(session, ambassadrice)}
    for page in pages:
        config = {
            "connecteur": "facebook_page",
            "page_id": page["id"],
            "page_nom": page["name"],
            "jeton_chiffre": chiffrer_texte(page["access_token"]),  # jeton de page longue durée, chiffré
            "ambassadrice_id": ambassadrice.id,
        }
        if page["id"] in existantes:
            source = existantes[page["id"]]
            source.config = {**source.config, **config}
            source.actif = True
        else:
            session.add(Source(nom=f"Page Facebook · {page['name']} · {secrets.token_hex(3)}", type="reseau_social",
                               mode="pull", config=config))
    session.commit()
    return len(pages)


@public.get("/oauth/facebook/retour", include_in_schema=False)
def retour_facebook(
    state: str,
    code: str | None = None,
    error_description: str | None = Query(None),
    session: Session = Depends(get_session),
):
    try:
        etat = json.loads(dechiffrer_texte(state, ttl_s=DUREE_LIEN_FACEBOOK_S))
    except ValueError:
        raise HTTPException(400, "Lien de connexion expiré : recommencez depuis votre espace")
    ambassadrice = _par_jeton(session, etat["jeton"])
    retour = f"{parametres.url_interface}/#/ambassadrice/{etat['jeton']}"
    if not code:
        return RedirectResponse(f"{retour}?facebook=annule")
    _consentement_requis(ambassadrice)
    with httpx.Client(timeout=30) as client:
        nombre = connecter_pages(session, ambassadrice, code, client)
    return RedirectResponse(f"{retour}?facebook=ok&pages={nombre}")
