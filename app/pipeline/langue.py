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
from app.pipeline import api_enarilab
from app.stockage import lire_audio

LANGUES_FRANCAISES = {"fr", "fra", "fre", "francais", "français"}


class EtapeLangue:
    nom = "langue"

    def __init__(self, url: str | None, cle: str | None = None, client: httpx.Client | None = None, timeout_s: float = 120,
                 type_api: str = "generique"):
        self.url = url
        self.cle = cle
        self.type_api = type_api  # « generique » : contrat supposé ci-dessus ; « enarilab » : api_enarilab.py
        self.client = client
        self.timeout_s = timeout_s

    @property
    def branchee(self) -> bool:
        return bool(self.url)

    def traiter(self, message: Message) -> bool:
        if message.texte_fr:
            return True
        if self.type_api == api_enarilab.TYPE_ENARILAB and self.branchee:
            # Même un texte déjà en français passe par l'API : c'est elle qui anonymise (numéros, courriels, noms
            # annoncés) et qui calcule les classes ABMS. Le hub ne garde alors que le texte anonymisé.
            return self._traiter_enarilab(message)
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

    def _traiter_enarilab(self, message: Message) -> bool:
        """API langue d'EnariLab. Renvoie False (message « en attente », à relancer) si la langue est inconnue ou si le
        serveur est éteint ou saturé : il n'est allumé que sur demande. Lève une erreur pour tout le reste."""
        langue = api_enarilab.code_langue(message.langue)
        if langue is None:
            return False  # l'API ne devine pas la langue : sans elle, rien à envoyer
        client = self.client or httpx.Client(timeout=self.timeout_s)
        meta = {"id_externe": f"hub-{message.id}", "source": "hub", "canal": message.canal, "zone": message.zone}
        try:
            if message.audio_chemin:
                octets, type_mime = lire_audio(message.audio_chemin)
                audio = (f"message-{message.id}.{message.audio_chemin.split('.')[1]}", octets, type_mime)
                resultat = api_enarilab.appeler(client, self.url, self.cle, langue, audio=audio, **meta)
            elif message.contenu:
                resultat = api_enarilab.appeler(client, self.url, self.cle, langue, texte=message.contenu, **meta)
            else:
                return False  # lien audio sans fichier récupéré : l'API ne lit pas les liens
        except api_enarilab.ErreurLangue as exc:
            if exc.temporaire:
                return False
            raise
        finally:
            if self.client is None:
                client.close()
        message.langue = message.langue or resultat["langue"]
        message.transcription = resultat["transcription"] or message.transcription
        message.extra = {**(message.extra or {}), "enarilab": resultat["enarilab"]}
        # Texte français : la traduction ; ou le texte lui-même quand la langue source est le français.
        message.texte_fr = resultat["traduction"] or (resultat["transcription"] if langue == "fra" else None)
        if not message.texte_fr:
            motifs = ", ".join((resultat["enarilab"]["a_relire"] or {}).get("motifs", [])) or "aucune traduction"
            raise ValueError(f"pas de traduction automatique pour cette langue ({motifs}) : à traiter par une personne")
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
