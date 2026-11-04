"""Moteur des appels en temps réel.

Pendant l'appel : le son arrive par petits morceaux ; on le découpe en segments de parole
(coupure sur un silence, ou au plus toutes les N secondes) ; chaque segment part aussitôt à
l'API de langue, et la transcription + traduction est diffusée en direct à l'écran.

À la fin de l'appel : un message est enregistré (audio chiffré, transcription, traduction),
puis classé comme n'importe quel autre message.

Confidentialité : seule la parole de l'appelante est conservée et analysée. Celle de la
conseillère est traduite en direct (utile si elle ne parle pas la langue) mais n'est pas stockée.
"""
import asyncio
import logging
import uuid
from collections import Counter, deque
from dataclasses import asdict, dataclass
from datetime import datetime, timezone

import httpx

from app.anonymisation import pseudonymiser
from app.appels.audio import pcm16_vers_wav, rms
from app.config import parametres
from app.db import SessionLocal
from app.models import Message
from app.pipeline import api_enarilab
from app.pipeline.executeur import traiter_ids
from app.stockage import enregistrer_audio

log = logging.getLogger("hub.appels")

PISTES = {"appelante": "Appelante", "conseillere": "Conseillère", "mixte": "Appel"}
PISTES_CONSERVEES = ("appelante", "mixte")  # « mixte » : les deux voix sur une seule piste
DELAI_FIN_TRADUCTIONS_S = 120


def creer_client_langue() -> httpx.AsyncClient:
    """Remplaçable dans les tests."""
    return httpx.AsyncClient(timeout=60)


@dataclass
class Segment:
    sequence: int
    piste: str
    debut_s: float
    fin_s: float
    langue: str | None = None
    transcription: str | None = None
    traduction: str | None = None
    etat: str = "en_cours"  # en_cours | traduit | en_attente (API non branchée) | erreur
    erreur: str | None = None


class Piste:
    def __init__(self, nom: str, frequence: int):
        self.nom = nom
        self.frequence = frequence
        self.enregistrement = bytearray()
        self.segment = bytearray()
        self.debut_segment_s = 0.0
        self.silence_s = 0.0
        self.parole = False

    def duree(self, octets) -> float:
        return len(octets) / 2 / self.frequence


class Appel:
    def __init__(self, gestionnaire: "Gestionnaire", source_id: int, source_nom: str, id_externe: str | None, frequence: int,
                 langue: str | None = None, appelant: str | None = None, zone: str | None = None, tranche_age: str | None = None):
        self.gestionnaire = gestionnaire
        self.id = uuid.uuid4().hex[:12]
        self.source_id, self.source_nom = source_id, source_nom
        self.id_externe = id_externe or f"appel-{self.id}"
        self.frequence = frequence
        self.langue, self.appelant, self.zone, self.tranche_age = langue, appelant, zone, tranche_age
        self.debut = datetime.now(timezone.utc)
        self.pistes: dict[str, Piste] = {}
        self.segments: list[Segment] = []
        self.taches: set[asyncio.Task] = set()
        self.etat = "en_cours"  # en_cours | finalisation | termine | erreur
        self.message_id: int | None = None
        self.categorie: str | None = None
        self.ecouteurs: set[asyncio.Queue] = set()

    # ---------- Réception du son ----------

    async def recevoir(self, nom_piste: str, pcm16: bytes) -> None:
        if self.etat != "en_cours" or not pcm16:
            return
        piste = self.pistes.setdefault(nom_piste, Piste(nom_piste, self.frequence))
        piste.enregistrement += pcm16
        piste.segment += pcm16
        if rms(pcm16) >= parametres.appels_seuil_parole:
            piste.parole, piste.silence_s = True, 0.0
        else:
            piste.silence_s += piste.duree(pcm16)
        longueur = piste.duree(piste.segment)
        if longueur >= parametres.appels_segment_max_s or (
            longueur >= parametres.appels_segment_min_s and piste.silence_s >= parametres.appels_silence_s
        ):
            self._couper(piste)

    def _couper(self, piste: Piste) -> None:
        donnees, debut, parole = bytes(piste.segment), piste.debut_segment_s, piste.parole
        piste.segment, piste.parole, piste.silence_s = bytearray(), False, 0.0
        piste.debut_segment_s = piste.duree(piste.enregistrement)
        if not parole or not donnees:
            return  # que du silence : rien à traduire
        segment = Segment(len(self.segments) + 1, piste.nom, round(debut, 2), round(debut + piste.duree(donnees), 2))
        self.segments.append(segment)
        self._diffuser_segment(segment)
        tache = asyncio.create_task(self._traduire(segment, donnees, piste.frequence))
        self.taches.add(tache)
        tache.add_done_callback(self.taches.discard)

    async def _traduire(self, segment: Segment, pcm16: bytes, frequence: int) -> None:
        if not parametres.langue_api_url:
            segment.etat, segment.erreur = "en_attente", "API de langue non branchée"
        else:
            try:
                resultat = await self.gestionnaire.traduire(self, segment, pcm16_vers_wav(pcm16, frequence))
                segment.langue = resultat.get("langue") or self.langue
                segment.transcription = resultat.get("transcription")
                segment.traduction = resultat.get("traduction")
                segment.etat = "traduit" if segment.traduction else "erreur"
                segment.erreur = None if segment.traduction else "pas de traduction renvoyée"
            except Exception as exc:  # une erreur sur un segment ne doit pas couper l'appel
                segment.etat, segment.erreur = "erreur", str(exc)[:200]
        self._diffuser_segment(segment)

    def _diffuser_segment(self, segment: Segment) -> None:
        self.gestionnaire.diffuser({"type": "segment", "appel_id": self.id, **asdict(segment)}, self)

    # ---------- Fin de l'appel ----------

    async def terminer(self) -> None:
        if self.etat != "en_cours":
            return
        self.etat = "finalisation"
        for piste in self.pistes.values():
            self._couper(piste)
        if self.taches:
            await asyncio.wait(set(self.taches), timeout=DELAI_FIN_TRADUCTIONS_S)
        try:
            self.message_id, self.categorie = await asyncio.to_thread(self._enregistrer)
            self.etat = "termine"
        except Exception:
            log.exception("Appel %s : enregistrement impossible", self.id)
            self.etat = "erreur"
        self.gestionnaire.cloturer(self)

    def _piste_principale(self) -> Piste | None:
        for nom in PISTES_CONSERVEES:
            if nom in self.pistes:
                return self.pistes[nom]
        return None

    def _enregistrer(self) -> tuple[int | None, str | None]:
        piste = self._piste_principale()
        if piste is None or not piste.enregistrement:
            return None, None
        segments = sorted((s for s in self.segments if s.piste == piste.nom), key=lambda s: s.sequence)
        traduits = [s for s in segments if s.traduction]
        langues = Counter(s.langue for s in segments if s.langue)
        chemin = enregistrer_audio(pcm16_vers_wav(bytes(piste.enregistrement), piste.frequence), "wav") \
            if parametres.appels_conserver_audio else None
        with SessionLocal() as session:
            message = Message(
                source_id=self.source_id,
                id_externe=self.id_externe,
                canal="audio",
                audio_chemin=chemin,
                langue=langues.most_common(1)[0][0] if langues else self.langue,
                transcription=" ".join(s.transcription for s in traduits if s.transcription) or None,
                # Toute la traduction n'est gardée que si chaque segment a été traduit ; sinon l'appel
                # complet repassera par l'API de langue (bouton « Relancer les messages en attente »).
                texte_fr=" ".join(s.traduction for s in traduits) if traduits and len(traduits) == len(segments) else None,
                survenu_le=self.debut,
                duree_s=round(piste.duree(piste.enregistrement)),
                zone=self.zone,
                tranche_age=self.tranche_age,
                personne_hash=pseudonymiser(self.source_id, self.appelant),
                statut="recu",
                extra={"temps_reel": True, "segments": len(segments), "segments_traduits": len(traduits)},
            )
            session.add(message)
            session.commit()
            message_id = message.id
        traiter_ids([message_id])  # classification (et traduction de l'appel complet si besoin)
        with SessionLocal() as session:
            return message_id, session.get(Message, message_id).categorie

    # ---------- Affichage ----------

    def resume(self, avec_segments: bool = True) -> dict:
        return {
            "appel_id": self.id,
            "source": self.source_nom,
            "debut": self.debut.isoformat(),
            "etat": self.etat,
            "langue": self.langue,
            "zone": self.zone,
            "duree_s": round(max((p.duree(p.enregistrement) for p in self.pistes.values()), default=0)),
            "message_id": self.message_id,
            "categorie": self.categorie,
            **({"segments": [asdict(s) for s in self.segments]} if avec_segments else {}),
        }


class Gestionnaire:
    """Tient la liste des appels en cours et diffuse les événements aux écrans « Appels en direct »."""

    def __init__(self):
        self.appels: dict[str, Appel] = {}
        self.recents: deque[Appel] = deque(maxlen=20)
        self.abonnes: set[asyncio.Queue] = set()
        self._client: httpx.AsyncClient | None = None

    def ouvrir(self, **kwargs) -> Appel:
        appel = Appel(self, **kwargs)
        self.appels[appel.id] = appel
        log.info("Appel %s ouvert (%s)", appel.id, appel.source_nom)
        self.diffuser({"type": "debut", **appel.resume()})
        return appel

    def cloturer(self, appel: Appel) -> None:
        self.appels.pop(appel.id, None)
        self.recents.appendleft(appel)
        log.info("Appel %s terminé : message %s, %s", appel.id, appel.message_id, appel.categorie)
        self.diffuser({"type": "fin", **appel.resume(avec_segments=False)}, appel)

    def diffuser(self, evenement: dict, appel: Appel | None = None) -> None:
        for file in list(self.abonnes) + list(appel.ecouteurs if appel else []):
            try:
                file.put_nowait(evenement)
            except asyncio.QueueFull:
                pass  # écran trop lent : il rattrapera avec l'état complet

    def abonner(self) -> asyncio.Queue:
        file = asyncio.Queue(maxsize=1000)
        self.abonnes.add(file)
        return file

    def desabonner(self, file: asyncio.Queue) -> None:
        self.abonnes.discard(file)

    def etat(self) -> dict:
        return {
            "type": "etat",
            "api_langue_branchee": bool(parametres.langue_api_url),
            "appels": [a.resume() for a in list(self.appels.values()) + list(self.recents)],
        }

    async def traduire(self, appel: Appel, segment: Segment, wav: bytes) -> dict:
        """Envoie un segment à l'API de langue (même adresse et même format que pour un fichier audio)."""
        if self._client is None:
            self._client = creer_client_langue()
        if parametres.langue_api_type == api_enarilab.TYPE_ENARILAB:
            langue = api_enarilab.code_langue(appel.langue)
            if langue is None:
                raise ValueError("langue de l'appel inconnue : l'API de langue ne la devine pas")
            resultat = await api_enarilab.appeler_async(
                self._client, parametres.langue_api_url, parametres.langue_api_cle, langue, wav, f"{appel.id}-{segment.sequence}.wav",
                id_externe=f"{appel.id}-{segment.sequence}", source="ligne_verte", canal="telephone", zone=appel.zone)
            if not resultat["traduction"] and langue == "fra":
                resultat["traduction"] = resultat["transcription"]
            return resultat
        en_tetes = {"Authorization": f"Bearer {parametres.langue_api_cle}"} if parametres.langue_api_cle else {}
        champs = {"langue": appel.langue or "", "langue_cible": "fr", "appel_id": appel.id,
                  "sequence": str(segment.sequence), "piste": segment.piste}
        reponse = await self._client.post(parametres.langue_api_url, data=champs, headers=en_tetes,
                                          files={"fichier": (f"{appel.id}-{segment.sequence}.wav", wav, "audio/wav")})
        reponse.raise_for_status()
        return reponse.json()


gestionnaire = Gestionnaire()
