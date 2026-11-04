"""Démo : connecte deux solutions fictives au hub et leur fait envoyer des messages.

Lancer d'abord le serveur (voir README), puis :  python demo/demo.py
"""
import os
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.config import parametres  # noqa: E402  (lit aussi le fichier .env)

HUB = os.environ.get("HUB_URL", "http://127.0.0.1:8000")
ADMIN = {"Authorization": f"Bearer {parametres.admin_token}"}


def connecter(client: httpx.Client, nom: str, type_: str, config: dict | None = None) -> str:
    """Crée la source (ou renouvelle sa clé si elle existe déjà) et renvoie sa clé API."""
    r = client.post("/admin/sources", headers=ADMIN, json={"nom": nom, "type": type_, "mode": "push", "config": config or {}})
    if r.status_code == 409:
        source = next(s for s in client.get("/admin/sources", headers=ADMIN).json() if s["nom"] == nom)
        r = client.post(f"/admin/sources/{source['id']}/cle", headers=ADMIN)
    r.raise_for_status()
    return r.json()["cle_api"]


def main():
    with httpx.Client(base_url=HUB, timeout=30) as client:
        # 1. Une ligne verte qui envoie au format commun du hub
        cle_lv = connecter(client, "Ligne Verte (démo)", "ligne_verte")
        r = client.post("/v1/messages", headers={"X-API-Key": cle_lv}, json={"messages": [
            {"id_externe": "LV-001", "contenu": "Depuis l'implant mes règles ne s'arrêtent plus", "langue": "fr",
             "survenu_le": "2026-10-20T09:12:00", "zone": "Cotonou", "tranche_age": "15-24", "consentement": True},
            {"id_externe": "LV-002", "canal": "audio", "audio_url": "https://exemple.bj/appels/lv-002.mp3", "langue": "fon",
             "survenu_le": "2026-10-20T10:40:00", "zone": "Abomey", "consentement": True},
            {"id_externe": "LV-003", "contenu": "Ma voisine dit que la piqûre rend stérile, c'est vrai ?", "langue": "fr",
             "survenu_le": "2026-10-21T14:02:00", "zone": "Bohicon", "consentement": True},
        ]})
        print("Ligne verte  ->", r.json())

        # 2. Un chatbot qui garde SON format : le mapping fait la conversion
        config_chatbot = {
            "mapping": {"id_externe": "conversation_id", "contenu": "question.text", "survenu_le": "timestamp",
                        "zone": "profil.ville", "id_personne": "profil.user_id"},
            "valeurs_par_defaut": {"consentement": True, "langue": "fr"},
        }
        cle_cb = connecter(client, "Chatbot (démo)", "chatbot", config_chatbot)
        r = client.post("/v1/messages", headers={"X-API-Key": cle_cb}, json={"messages": [
            {"conversation_id": "c-981", "question": {"text": "Quelle méthode choisir si je veux un enfant dans 2 ans ?"},
             "timestamp": "2026-10-22T18:30:00", "profil": {"ville": "Parakou", "user_id": "u-55"}},
            {"conversation_id": "c-982", "question": {"text": "J'ai pris 6 kilos avec la pilule, c'est normal ?"},
             "timestamp": "2026-10-22T19:05:00", "profil": {"ville": "Cotonou", "user_id": "u-12"}},
        ]})
        print("Chatbot      ->", r.json())

        print("\nÉtat des prises :", client.get("/admin/etat", headers=ADMIN).json())
        print("Statistiques   :", client.get("/admin/statistiques", headers=ADMIN).json())


if __name__ == "__main__":
    main()
