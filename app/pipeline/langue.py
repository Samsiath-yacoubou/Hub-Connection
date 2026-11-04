"""PRISE N°1 : API de langue (détection, transcription, traduction en français).

Tant que HUB_LANGUE_API_URL n'est pas renseignée, les messages qui ne sont pas en français
restent au statut "en_attente" et seront traités dès que la prise sera branchée
(POST /admin/messages/retraiter).

Contrat supposé (à ajuster dans `_appeler` quand on aura la documentation de votre API) :
    POST {HUB_LANGUE_API_URL}
    - texte ou lien audio : JSON {"texte": "...", "audio_url": "...", "langue": "fon", "langue_cible": "fr"}
    - audio stocké par le hub : multipart, champ "fichier" + champs texte langue / langue_cible
    -> {"langue": "fon", "transcription": "...", "traduction": "..."}
"""
import httpx

from app.models import Message
from app.stockage import lire_audio

LANGUES_FRANCAISES = {"fr", "fra", "fre", "francais", "français"}


class EtapeLangue:
    nom = "langue"

    def __init__(self, url: str | None, cle: str | None = None, client: httpx.Client | None = None, timeout_s: float = 120):
        self.url = url
        self.cle = cle
        self.client = client
        self.timeout_s = timeout_s

    @property
    def branchee(self) -> bool:
        return bool(self.url)

    def traiter(self, message: Message) -> bool:
        if message.texte_fr:
            return True
        if message.canal == "texte" and (message.langue or "") in LANGUES_FRANCAISES:
            message.langue = "fr"
            message.texte_fr = message.contenu
            return True
        if not self.branchee:
            return False

        resultat = self._appeler(message)
        message.langue = resultat.get("langue") or message.langue
        message.transcription = resultat.get("transcription") or message.transcription
        message.texte_fr = resultat.get("traduction")
        if not message.texte_fr:
            raise ValueError("l'API de langue n'a pas renvoyé de traduction")
        return True

    def _appeler(self, message: Message) -> dict:
        corps = {
            "texte": message.contenu,
            "audio_url": message.audio_url,
            "langue": message.langue,
            "langue_cible": "fr",
        }
        en_tetes = {"Authorization": f"Bearer {self.cle}"} if self.cle else {}
        client = self.client or httpx.Client(timeout=self.timeout_s)
        try:
            if message.audio_chemin:
                octets, type_mime = lire_audio(message.audio_chemin)
                champs = {"langue": message.langue or "", "langue_cible": "fr"}
                fichier = {"fichier": (f"message-{message.id}.{message.audio_chemin.split('.')[1]}", octets, type_mime)}
                reponse = client.post(self.url, data=champs, files=fichier, headers=en_tetes)
            else:
                reponse = client.post(self.url, json=corps, headers=en_tetes)
            reponse.raise_for_status()
            return reponse.json()
        finally:
            if self.client is None:
                client.close()
