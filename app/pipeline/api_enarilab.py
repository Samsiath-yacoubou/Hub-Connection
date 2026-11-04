"""Client de l'API langue d'EnariLab (transcription, traduction en français, anonymisation, classes ABMS).

Documentation : https://enarilab.xyz/developpeurs (contrat OpenAPI téléchargeable sur la même page).

Activer avec, dans le .env :
    HUB_LANGUE_API_TYPE=enarilab
    HUB_LANGUE_API_URL=https://<adresse communiquée avec la clé>      (sans /v2/...)
    HUB_LANGUE_API_CLE=enl_...                                       (envoyée dans l'en-tête X-API-Key)

Ce module ne fait que construire la requête et lire la réponse ; l'envoi reste dans `EtapeLangue` (synchrone, messages
reçus) et dans `Gestionnaire.traduire` (asynchrone, appels en direct), pour que les deux chemins parlent exactement
le même contrat.

Ce que l'API ne fait PAS (voir le guide) : elle ne devine pas la langue, ne lit pas un lien audio (le hub envoie le
fichier), ne traduit pas le baatonum, le waama, le dendi, etc. (elle les transcrit seulement), n'accepte pas plus de
30 secondes d'audio par appel, et n'est pas allumée en permanence (réponse 502/503 ou aucune réponse = réessayer plus tard).
"""
from __future__ import annotations

import httpx

TYPE_ENARILAB = "enarilab"

# Codes du hub (et usages courants) -> codes de l'API. Les codes de l'API sont acceptés tels quels.
CODES_LANGUE = {
    "fr": "fra", "fra": "fra", "fre": "fra", "francais": "fra", "français": "fra",
    "fon": "fon", "yo": "yor", "yor": "yor", "yoruba": "yor", "ee": "ewe", "ewe": "ewe",
    "bba": "bba", "baatonum": "bba", "bariba": "bba", "wwa": "wwa", "waama": "wwa",
    "ddn": "ddn", "dendi": "ddn", "tbz": "tbz", "ditammari": "tbz",
    "gej": "gej", "mina": "gej", "ntm": "ntm", "natemba": "ntm", "naténi": "ntm", "pil": "pil", "yom": "pil",
}


class ErreurLangue(Exception):
    """Erreur de l'API de langue. `temporaire` : le service est éteint, en pause ou saturé, réessayer plus tard."""

    def __init__(self, message: str, code: str = "erreur", temporaire: bool = False):
        super().__init__(message)
        self.code, self.temporaire = code, temporaire


def code_langue(langue: str | None) -> str | None:
    """Code attendu par l'API, ou None si la langue est vide ou inconnue (l'API ne la devine pas)."""
    return CODES_LANGUE.get((langue or "").strip().lower())


def adresse(url: str, audio: bool) -> str:
    base = url.rstrip("/")
    for suffixe in ("/v2/analyser/texte", "/v2/analyser"):
        if base.endswith(suffixe):
            base = base[: -len(suffixe)]
    return base + ("/v2/analyser" if audio else "/v2/analyser/texte")


def en_tetes(cle: str | None) -> dict:
    return {"X-API-Key": cle} if cle else {}


def champs(langue: str, id_externe: str | None = None, source: str | None = None, canal: str | None = None, zone: str | None = None) -> dict:
    """Champs communs. Le consentement est vérifié en amont par le hub : un message sans consentement n'arrive jamais ici."""
    champs = {"langue": langue, "consentement": "true", "source": source, "canal": canal, "zone": zone, "external_id": id_externe}
    return {k: str(v)[:120] for k, v in champs.items() if v}


def corps_texte(texte: str, **kw) -> dict:
    return {"texte": texte, **champs(**kw), "consentement": True}


def lire_reponse(reponse: httpx.Response) -> dict:
    """Réponse HTTP -> {langue, transcription, traduction, enarilab}. Lève ErreurLangue si l'appel a échoué."""
    if reponse.status_code >= 400:
        corps = {}
        try:
            corps = reponse.json().get("erreur", {})
        except Exception:
            pass
        code, message = corps.get("code", f"http_{reponse.status_code}"), corps.get("message", f"HTTP {reponse.status_code}")
        temporaire = reponse.status_code in (429, 502, 503, 504)
        if reponse.status_code == 401:
            message = "clé refusée par l'API de langue (HUB_LANGUE_API_CLE absente, révoquée ou erronée)"
        raise ErreurLangue(f"{code} : {message}", code, temporaire)
    brut = reponse.json()
    traduction = (brut.get("traduction") or {}).get("texte")
    # Le texte renvoyé est ANONYMISÉ (numéros, courriels, noms annoncés remplacés) : c'est lui que le hub garde,
    # jamais la transcription brute.
    transcription = brut.get("texte_source") or (brut.get("transcription") or {}).get("texte")
    code = (brut.get("langue") or {}).get("code")
    classification = brut.get("classification") or {}
    return {
        "langue": "fr" if code == "fra" else code,
        "transcription": transcription,
        "traduction": traduction,
        "enarilab": {
            "version_api": brut.get("modeles"),
            "taxonomie": (classification.get("taxonomie") or {}).get("version"),
            "classes": classification.get("classes") or [],
            "principale": classification.get("principale"),
            "urgence": bool((brut.get("urgence") or {}).get("detectee")),
            "a_relire": brut.get("a_relire") or {},
            "id": brut.get("id"),
        },
    }


# ---------------------------- Envoi synchrone (messages reçus) ----------------------------
def appeler(client: httpx.Client, url: str, cle: str | None, langue: str, *, texte: str | None = None,
            audio: tuple[str, bytes, str] | None = None, **meta) -> dict:
    """Une analyse : `audio` = (nom, octets, type MIME) ou `texte`."""
    try:
        if audio:
            r = client.post(adresse(url, True), data={k: v for k, v in champs(langue, **meta).items()},
                            files={"audio": audio}, headers=en_tetes(cle))
        else:
            r = client.post(adresse(url, False), json=corps_texte(texte or "", langue=langue, **meta), headers=en_tetes(cle))
    except httpx.TransportError as exc:  # serveur éteint, en pause ou injoignable
        raise ErreurLangue(f"API de langue injoignable ({type(exc).__name__})", "injoignable", True) from exc
    return lire_reponse(r)


# ---------------------------- Envoi asynchrone (appels en direct) ----------------------------
async def appeler_async(client: httpx.AsyncClient, url: str, cle: str | None, langue: str, wav: bytes, nom: str, **meta) -> dict:
    try:
        r = await client.post(adresse(url, True), data=champs(langue, **meta), files={"audio": (nom, wav, "audio/wav")}, headers=en_tetes(cle))
    except httpx.TransportError as exc:
        raise ErreurLangue(f"API de langue injoignable ({type(exc).__name__})", "injoignable", True) from exc
    return lire_reponse(r)
