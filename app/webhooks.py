"""Traduction des notifications envoyées par les plateformes de chatbot vers le format commun du hub.

- meta     : API WhatsApp Business de Meta (Cloud API)
- turn     : Turn.io (même format de message que WhatsApp)
- rapidpro : RapidPro / TextIt (action « Appeler un webhook » d'un flux)

Le hub ne garde ni le numéro de téléphone (pseudonymisé), ni le nom du profil WhatsApp.
"""
import base64
import hashlib
import hmac
import os
from datetime import datetime, timezone
from typing import Any

FORMATS = ("meta", "turn", "rapidpro")


def _horodatage(valeur: Any) -> str:
    """Les plateformes envoient soit un timestamp Unix, soit une date ISO."""
    if valeur is None:
        return datetime.now(timezone.utc).isoformat()
    if isinstance(valeur, (int, float)) or (isinstance(valeur, str) and valeur.isdigit()):
        return datetime.fromtimestamp(int(valeur), tz=timezone.utc).isoformat()
    return str(valeur)


def _message_whatsapp(m: dict, fournisseur: str) -> dict | None:
    """Un message au format WhatsApp (Meta et Turn.io)."""
    type_ = m.get("type")
    base = {
        "id_externe": m.get("id"),
        "survenu_le": _horodatage(m.get("timestamp")),
        "id_personne": m.get("from"),
        "extra": {"plateforme": fournisseur, "type_whatsapp": type_},
    }
    if type_ == "text":
        return {**base, "canal": "texte", "contenu": (m.get("text") or {}).get("body")}
    if type_ in ("audio", "voice"):
        media = m.get(type_) or {}
        base["extra"].update({"meta_media_id": media.get("id"), "media_fournisseur": fournisseur, "media_type": media.get("mime_type")})
        return {**base, "canal": "audio"}
    if type_ == "interactive":
        reponse = (m.get("interactive") or {})
        choix = reponse.get("button_reply") or reponse.get("list_reply") or {}
        return {**base, "canal": "texte", "contenu": choix.get("title")}
    if type_ == "button":
        return {**base, "canal": "texte", "contenu": (m.get("button") or {}).get("text")}
    return None  # images, localisation, autocollants... : ignorés


def convertir(format_: str, corps: dict) -> list[dict]:
    if format_ == "meta":
        messages = []
        for entree in corps.get("entry") or []:
            for changement in entree.get("changes") or []:
                for m in (changement.get("value") or {}).get("messages") or []:
                    messages.append(_message_whatsapp(m, "meta"))
        return [m for m in messages if m]

    if format_ == "turn":
        return [m for m in (_message_whatsapp(m, "turn") for m in corps.get("messages") or []) if m]

    if format_ == "rapidpro":
        entree = corps.get("input") or {}
        texte = entree.get("text") or (corps.get("results") or {}).get("question", {}).get("value")
        if not texte:
            return []
        run = corps.get("run") or {}
        identifiant = entree.get("uuid") or f"{run.get('uuid')}:{len(corps.get('path') or [])}"
        contact = corps.get("contact") or {}
        return [{
            "id_externe": identifiant,
            "canal": "texte",
            "contenu": texte,
            "survenu_le": _horodatage(entree.get("created_on") or run.get("created_on")),
            "id_personne": contact.get("uuid"),
            "extra": {"plateforme": "rapidpro", "flux": (corps.get("flow") or {}).get("name")},
        }]

    raise ValueError(f"format inconnu : {format_}")


def _secret(config: dict, cle: str) -> str | None:
    valeur = config.get(cle)
    return os.path.expandvars(valeur) if valeur else None


def verifier_signature(format_: str, config: dict, corps_brut: bytes, en_tetes: dict) -> bool:
    """Vérifie que la notification vient bien de la plateforme (si un secret est configuré pour la source)."""
    if format_ == "meta":
        secret = _secret(config, "meta_app_secret")
        if not secret:
            return True
        attendu = "sha256=" + hmac.new(secret.encode(), corps_brut, hashlib.sha256).hexdigest()
        return hmac.compare_digest(en_tetes.get("x-hub-signature-256", ""), attendu)
    if format_ == "turn":
        secret = _secret(config, "turn_secret")
        if not secret:
            return True
        attendu = base64.b64encode(hmac.new(secret.encode(), corps_brut, hashlib.sha256).digest()).decode()
        return hmac.compare_digest(en_tetes.get("x-turn-hook-signature", ""), attendu)
    return True
