"""Génère un an de données FICTIVES pour faire vivre le tableau de bord.

    python demo/generer_donnees.py            # crée les sources [DÉMO] et ~4 000 messages
    python demo/generer_donnees.py --purger   # supprime toutes les données [DÉMO]

Les messages en langue locale sont créés comme s'ils avaient déjà été traduits
(classe_par = "simulation") : aucune vraie traduction n'a lieu ici.
Deux tendances sont glissées volontairement pour que le hub les détecte :
  - saignements avec l'implant en hausse dans le Borgou (3 dernières semaines) ;
  - rumeur « l'injectable rend stérile » en hausse dans le Zou (2 dernières semaines).
"""
import argparse
import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import delete, select  # noqa: E402

from app.anonymisation import pseudonymiser  # noqa: E402
from app.db import SessionLocal, init_db  # noqa: E402
from app.models import Message, Source  # noqa: E402

PREFIXE = "[DÉMO] "

SOURCES = [
    ("Ligne Verte ABMS", "ligne_verte", "push", 0.34),
    ("Chatbot Santé Jeunes", "chatbot", "push", 0.24),
    ("Appli Suivi du cycle", "application", "pull", 0.18),
    ("Plateforme Info PF", "plateforme_info", "fichier", 0.12),
    ("Page Facebook publique", "reseau_social", "pull", 0.12),
]

# Département -> (poids de population, langues locales parlées)
ZONES = {
    "Littoral": (0.13, ["fon"]),
    "Atlantique": (0.14, ["fon"]),
    "Ouémé": (0.11, ["fon", "yo"]),
    "Borgou": (0.10, ["bba", "ddn"]),
    "Zou": (0.08, ["fon"]),
    "Plateau": (0.06, ["yo"]),
    "Collines": (0.07, ["yo", "fon"]),
    "Mono": (0.05, ["gej", "ajg"]),
    "Couffo": (0.06, ["ajg"]),
    "Atacora": (0.07, ["tbz"]),
    "Donga": (0.05, ["ddn"]),
    "Alibori": (0.08, ["ddn", "bba"]),
}

METHODES = ["implant", "pilule", "injectable", "diu", "preservatif", "collier"]
POIDS_METHODES = [0.26, 0.22, 0.26, 0.08, 0.12, 0.06]

PHRASES = {
    "cycle_effets_physiques": [
        "Depuis {m} mes règles sont irrégulières",
        "Je saigne depuis deux semaines avec {m}",
        "Je n'ai plus mes règles depuis que j'utilise {m}, est-ce normal ?",
        "J'ai des maux de tête fréquents avec {m}",
        "J'ai pris du poids depuis {m}",
        "J'ai des douleurs au ventre depuis que j'ai commencé {m}",
    ],
    "corps_humeur_fertilite": [
        "Est-ce que je pourrai avoir un enfant après avoir arrêté {m} ?",
        "Mon humeur a changé depuis {m}, je suis souvent triste",
        "J'ai des boutons d'acné depuis {m}",
        "Ma libido a baissé avec {m}",
    ],
    "choix_changement_arret": [
        "Quelle méthode choisir après mon accouchement ?",
        "Je veux arrêter {m}, comment faire ?",
        "Je voudrais changer {m} pour autre chose",
        "Où trouver {m} près de chez moi et quel est le prix ?",
        "Combien coûte {m} au centre de santé ?",
    ],
    "idees_recues_rumeurs": [
        "On dit que {m} rend stérile, c'est vrai ?",
        "Ma voisine dit que {m} donne le cancer",
        "Il paraît que {m} fait grossir pour toujours",
        "On dit que {m} reste dans le corps après l'arrêt",
    ],
    "autre": ["Bonjour, je voudrais parler à une conseillère", "Merci pour vos conseils"],
}
POIDS_CATEGORIES = {"cycle_effets_physiques": 0.38, "corps_humeur_fertilite": 0.17, "choix_changement_arret": 0.25,
                    "idees_recues_rumeurs": 0.14, "autre": 0.06}
NOM_METHODE = {"implant": "l'implant", "pilule": "la pilule", "injectable": "l'injectable", "diu": "le stérilet",
               "preservatif": "le préservatif", "collier": "le collier du cycle"}
TRANCHES = ["15-19", "20-24", "25-34", "35-49"]


def choisir(poids: dict):
    return random.choices(list(poids), weights=list(poids.values()))[0]


def creer_sources(session) -> list[Source]:
    sources = []
    for nom, type_, mode, _ in SOURCES:
        nom_complet = PREFIXE + nom
        source = session.scalar(select(Source).where(Source.nom == nom_complet))
        if source is None:
            config = {"url": "https://exemple.invalid/api", "demo": True} if mode == "pull" else {"demo": True}
            source = Source(nom=nom_complet, type=type_, mode=mode, config=config)
            session.add(source)
        sources.append(source)
    session.commit()
    return sources


def fiche_conseillere(categorie):
    autres = [c for c in POIDS_CATEGORIES if c != categorie]
    return {
        "motif_declare": categorie if random.random() < 0.85 else random.choice(autres),
        "duree_s": int(random.gauss(300, 120)) if random.random() < 0.95 else None,
        "issue_appel": random.choices(["information", "orientation", "reference", "rappel"], weights=[0.55, 0.3, 0.1, 0.05])[0],
        "conseillere_hash": pseudonymiser(0, f"conseillere-{random.randint(1, 9)}"),
    }


def message(source, quand, zone, categorie, methode, personne, statut="traite"):
    langues_locales = ZONES[zone][1]
    # Ligne verte : beaucoup d'appels en langue locale ; chatbot et appli surtout en français
    part_locale = {"ligne_verte": 0.65, "chatbot": 0.15, "application": 0.1, "plateforme_info": 0.05, "reseau_social": 0.2}[source.type]
    langue = random.choice(langues_locales) if random.random() < part_locale else "fr"
    audio = source.type == "ligne_verte" and random.random() < 0.8
    texte = random.choice(PHRASES[categorie]).format(m=NOM_METHODE.get(methode, "ma méthode"))
    en_attente = statut != "traite"
    return Message(
        source_id=source.id,
        id_externe=f"demo-{random.getrandbits(64):x}",
        canal="audio" if audio else "texte",
        contenu=None if audio else texte,
        audio_url=f"https://exemple.invalid/appels/{random.getrandbits(32):x}.mp3" if audio else None,
        langue=langue,
        transcription="(transcription simulée)" if audio and not en_attente else None,
        texte_fr=None if en_attente else texte,
        categorie=None if en_attente else categorie,
        classe_par=None if en_attente else "simulation",
        methode=methode if "{m}" in " ".join(PHRASES[categorie]) else None,
        zone=zone,
        tranche_age=random.choices(TRANCHES, weights=[0.25, 0.35, 0.28, 0.12])[0],
        personne_hash=pseudonymiser(source.id, f"demo-{personne}"),
        survenu_le=quand,
        recu_le=quand + timedelta(minutes=random.randint(1, 90)),
        traite_le=None if en_attente else quand + timedelta(minutes=random.randint(91, 200)),
        statut="en_attente" if en_attente else "traite",
        # Fiche de la conseillère (ligne verte) : d'accord avec le classement dans ~85 % des cas
        **(fiche_conseillere(categorie) if source.type == "ligne_verte" else {}),
        erreur="langue : service non branché ou données manquantes" if en_attente else None,
        extra={"demo": True},
    )


def generer(jours: int = 365, par_jour: float = 10.0) -> int:
    random.seed(2030)
    init_db()
    with SessionLocal() as session:
        sources = creer_sources(session)
        poids_sources = [s[3] for s in SOURCES]
        maintenant = datetime.now(timezone.utc)
        poids_zones = {z: p for z, (p, _) in ZONES.items()}
        messages = []

        for j in range(jours, -1, -1):
            jour = maintenant - timedelta(days=j)
            croissance = 0.6 + 0.4 * (jours - j) / jours  # adoption progressive des solutions
            saison = 1.15 if jour.month in (3, 4, 5) else 1.0  # saison chaude
            for _ in range(int(random.gauss(par_jour * croissance * saison, 2)) or 1):
                quand = jour.replace(hour=random.randint(6, 21), minute=random.randint(0, 59), second=0, microsecond=0)
                if quand > maintenant:
                    continue
                source = random.choices(sources, weights=poids_sources)[0]
                categorie = choisir(POIDS_CATEGORIES)
                methode = random.choices(METHODES, weights=POIDS_METHODES)[0]
                zone = choisir(poids_zones)
                # Les messages très récents en langue locale attendent l'API de langue
                statut = "en_attente" if j < 3 and random.random() < 0.3 else "traite"
                messages.append(message(source, quand, zone, categorie, methode, random.randint(1, 2500), statut))

            # Tendance 1 : saignements avec l'implant dans le Borgou, dispersés entre 3 sources
            if j <= 21:
                for _ in range(random.choice([1, 1, 2])):
                    source = random.choice(sources[:3])
                    quand = jour.replace(hour=random.randint(7, 20), minute=random.randint(0, 59))
                    if quand <= maintenant:
                        m = message(source, quand, "Borgou", "cycle_effets_physiques", "implant", random.randint(1, 2500))
                        m.texte_fr = m.contenu = random.choice(["Je saigne depuis trois semaines avec l'implant",
                                                                "Depuis l'implant mes règles ne s'arrêtent plus"])
                        m.contenu = None if m.canal == "audio" else m.contenu
                        messages.append(m)
            # Tendance 2 : rumeur sur l'injectable dans le Zou
            if j <= 14 and random.random() < 0.8:
                source = random.choice([sources[1], sources[4], sources[0]])
                quand = jour.replace(hour=random.randint(7, 20), minute=random.randint(0, 59))
                if quand <= maintenant:
                    m = message(source, quand, "Zou", "idees_recues_rumeurs", "injectable", random.randint(1, 2500))
                    m.texte_fr = "On dit que l'injectable rend stérile à vie, c'est vrai ?"
                    m.contenu = None if m.canal == "audio" else m.texte_fr
                    messages.append(m)

        session.add_all(messages)
        for s in sources:
            if s.mode == "pull":
                s.derniere_synchro = maintenant - timedelta(minutes=random.randint(5, 50))
        session.commit()
        return len(messages)


def purger() -> int:
    init_db()
    with SessionLocal() as session:
        ids = session.scalars(select(Source.id).where(Source.nom.startswith(PREFIXE))).all()
        n = session.execute(delete(Message).where(Message.source_id.in_(ids))).rowcount
        session.execute(delete(Source).where(Source.id.in_(ids)))
        session.commit()
        return n


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--purger", action="store_true", help="supprimer les données de démonstration")
    args = parser.parse_args()
    if args.purger:
        print(f"{purger()} messages de démonstration supprimés.")
    else:
        purger()
        print(f"{generer()} messages de démonstration créés.")
