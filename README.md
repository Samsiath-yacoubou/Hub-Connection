# Hub de connexion des solutions de planification familiale

Ce hub connecte les solutions existantes (lignes vertes, chatbots, applications, plateformes d'information). Il reçoit leurs données, les convertit dans un **format commun** et les transmet aux **API de langue et de classification**.

```
 Ligne verte ─┐ push   ┌──────────────────────────────┐   ┌─ PRISE 1 : API de langue (vos équipes)
 Chatbot ─────┤ pull   │ HUB                          │──>│   détection, transcription, traduction
 Application ─┤ fichier│ clés API · mapping · consent.│   └─ PRISE 2 : API de classification (IA)
 Plateforme ──┘        │ anonymisation · dédoublonnage│
                       └──────────────┬───────────────┘
                                      └─> consultation, statistiques, export CSV
```

## Démarrer

**Le plus simple : double-cliquer sur `demarrer.bat`.** Il vérifie la base de données, lance le hub et l'interface dans deux fenêtres réduites (« Hub » et « Interface », à ne pas fermer), puis ouvre http://localhost:5173. Pour tout arrêter, il suffit de fermer ces deux fenêtres.

Démarrage manuel, si besoin :

```powershell
cd C:\Users\USER\hub_connecteurs
.\.venv\Scripts\Activate.ps1
uvicorn app.main:app --reload
```

Ouvrez ensuite **http://127.0.0.1:8000/docs** : toutes les routes y sont testables depuis le navigateur. Pour les routes d'administration, cliquez sur le bouton « Authorize » et saisissez le jeton `HUB_ADMIN_TOKEN` du fichier `.env`.

Les réglages se trouvent dans le fichier **`.env`** : base de données, jeton administrateur, adresses des API. Ce fichier contient des mots de passe : ne le partagez jamais. Le modèle à recopier est `.env.example`.

**Base de données** : PostgreSQL 18, installé sur ce PC (service Windows `postgresql-x64-18`, port 5432, base `hub`, utilisateur `hub`). Les tables sont créées automatiquement au démarrage. Pour explorer la base, ouvrez pgAdmin 4, installé avec PostgreSQL.

### Interface web (React)

Dans un second terminal, pendant que le hub tourne :

```powershell
cd C:\Users\USER\hub_connecteurs\frontend
npm install      # la première fois seulement
npm run dev
```

Ouvrez **http://localhost:5173** et connectez-vous avec le jeton `HUB_ADMIN_TOKEN`. L'interface comporte quatre onglets :

- **Tableau de bord** : chiffres clés, état des deux prises, répartition par préoccupation, langue, zone, méthode et source.
- **Solutions connectées** : connecter une solution, afficher sa clé (une seule fois), générer une nouvelle clé, modifier la config, synchroniser, désactiver.
- **Messages** : filtres, détail d'un message au clic, export CSV.
- **Simulateur** : joue le rôle d'une solution partenaire (envoi de messages, import CSV/JSON) pour tester une clé de bout en bout.

### Autres commandes

- Données de démonstration pour le tableau de bord (un an de messages **fictifs**, sources préfixées `[DÉMO]`) : `python demo\generer_donnees.py`. Pour les supprimer : `python demo\generer_donnees.py --purger`.
- Démo (dans un second terminal) : `python demo\demo.py`
- Tests : `python -m pytest` (ils utilisent une base temporaire et ne touchent jamais à PostgreSQL)

## Connecter une solution

Les routes `/admin/...` sont réservées aux administrateurs. Elles demandent l'en-tête `Authorization: Bearer <HUB_ADMIN_TOKEN>`.

| Mode | La solution... | Ce qu'on fait |
|---|---|---|
| `push` | envoie ses données au hub | `POST /admin/sources`, puis on lui transmet la clé API renvoyée (affichée **une seule fois**). Elle appelle `POST /v1/messages` avec l'en-tête `X-API-Key`. |
| `pull` | expose une API | `POST /admin/sources` avec l'`url` de son API dans `config`. Le hub l'interroge tout seul toutes les 5 minutes, ou à la demande avec `POST /admin/sources/{id}/synchroniser`. |
| `fichier` | n'a pas d'API | Elle dépose un CSV ou un JSON sur `POST /v1/fichier`. |

### Format commun d'un message

| Champ | Obligatoire | Description |
|---|---|---|
| `id_externe` | oui | identifiant du message chez la source (sert au dédoublonnage) |
| `consentement` | oui | `true` ou `oui`. **Sans consentement, le message est refusé et rien n'est stocké.** |
| `survenu_le` | oui | date ISO, ex. `2026-10-20T09:12:00` |
| `canal` | non | `texte` (par défaut) ou `audio` |
| `contenu` / `audio_url` | l'un des deux | texte du message, ou lien vers l'enregistrement |
| `langue` | non | `fr`, `fon`, `yo`... |
| `zone`, `tranche_age`, `methode` | non | |
| `id_personne` | non | pseudonymisé à la réception, jamais stocké en clair |
| `extra` | non | toute autre information utile |

### La solution a son propre format ? On configure un mapping

Inutile de lui demander de changer quoi que ce soit : on déclare la correspondance des champs dans la config de la source.

```json
{
  "mapping": {"id_externe": "conversation_id", "contenu": "question.text", "survenu_le": "timestamp", "zone": "profil.ville"},
  "valeurs_par_defaut": {"consentement": true, "langue": "fr"}
}
```

Pour une source en mode pull, on ajoute dans la même config : `url`, `en_tetes` (les secrets s'écrivent `${NOM_VARIABLE}` et restent hors de la base), `chemin_liste`, `parametre_curseur` et `champ_curseur`. Voir [app/connecteurs/rest.py](app/connecteurs/rest.py).

Pour un connecteur d'un autre type (SFTP, base de données, API réseaux sociaux...), on écrit une classe dans `app/connecteurs/` et on l'ajoute à [registre.py](app/connecteurs/registre.py).

## Les deux prises

| Prise | Variable | Tant qu'elle n'est pas branchée |
|---|---|---|
| API de langue | `HUB_LANGUE_API_URL` | Les messages en français passent directement. Les autres (fon, audio...) restent `en_attente`. |
| API de classification | `HUB_CLASSIFICATION_API_URL` | Classement provisoire par mots-clés (`classe_par = mots_cles`). |

Une fois une prise branchée, `POST /admin/messages/retraiter` relance tous les messages en attente. `GET /admin/etat` indique ce qui est branché.

Le format d'échange attendu est décrit en tête de [app/pipeline/langue.py](app/pipeline/langue.py) et de [app/pipeline/classification.py](app/pipeline/classification.py). **Il s'agit d'une supposition** : quand on aura la documentation de votre API, il suffira d'adapter la fonction `_appeler`.

## Protection des données

- Consentement obligatoire. Un message sans consentement n'est pas stocké.
- Numéros de téléphone et emails masqués dans les textes (`[telephone]`, `[email]`).
- Identifiants des personnes pseudonymisés (HMAC avec un sel secret).
- Clés API stockées sous forme hachée. Une clé peut être renouvelée, et une source désactivée en un appel.
- Les rapports d'erreur ne renvoient jamais le contenu des messages.

## Espace données pour les institutions

Les institutions (ministères, Partenariat de Ouagadougou, bailleurs, chercheurs) reçoivent une **clé d'accès** depuis la page **Institutions**. Elles s'en servent pour se connecter à l'interface. Elles y voient le tableau de bord et la page **Jeux de données**, sans aucun accès à l'administration.

| Jeu de données | Niveau | Contenu |
|---|---|---|
| Préoccupations par semaine | agrégé | semaine × zone × préoccupation × langue × méthode × type de solution |
| Synthèse mensuelle par zone | agrégé | mois × zone × préoccupation, avec la part de chaque préoccupation |
| Signaux émergents | agrégé | hausses inhabituelles des 14 derniers jours |
| Fiabilité du classement | agrégé | préoccupation notée par la conseillère comparée au classement automatique |
| Messages anonymisés | **détaillé** | une ligne par message traduit et classé, date arrondie au jour |

- **Formats** : CSV (standard, virgule, UTF-8), Excel (avec les onglets Dictionnaire et À propos) et JSON (avec les métadonnées).
- **Filtres** : période, zone, langue, préoccupation.
- **Accès automatique** : avec la même clé, `GET /donnees/jeux/<jeu>?format=csv&depuis=…`. La liste des jeux et leurs dictionnaires sont sur `GET /donnees/catalogue`.

**Protection des personnes :**
- aucune donnée directement identifiante ;
- le nom des solutions partenaires est remplacé par leur type ;
- **secret statistique** : dans les jeux agrégés, les effectifs de 1 à 4 sont masqués. Le seuil se règle avec `HUB_SEUIL_SECRET` ;
- chaque téléchargement est inscrit dans un journal, visible sur la page Institutions.

## Connecteurs disponibles

| Solution | Connexion | Détail |
|---|---|---|
| Ligne verte, **en direct** | Son de l'appel en temps réel : Asterisk (AudioSocket), Twilio, WebSocket générique | Traduction phrase par phrase dans l'onglet **Appels en direct**, puis enregistrement et classement automatiques |
| Ligne verte, après l'appel | `POST /v1/audio`, onglet **Fiche d'appel**, import CSV | Audio chiffré ; préoccupation de la conseillère comparée à l'IA |
| WhatsApp (API Meta) | Webhook `POST /v1/webhooks/meta` | Signature vérifiée, notes vocales téléchargées |
| Turn.io | Webhook `POST /v1/webhooks/turn` | Signature vérifiée, notes vocales téléchargées |
| RapidPro / TextIt | Webhook `POST /v1/webhooks/rapidpro` ou lecture par API | |
| Page Facebook (ambassadrice) | Connexion officielle Facebook, puis lecture des commentaires | Seuls les commentaires liés à la contraception sont gardés |
| Historique Facebook (ambassadrice) | Archive analysée dans le navigateur | Messages privés exclus, sélection relue par l'ambassadrice |
| Application, plateforme | Push, pull REST, fichier | Mapping des champs |

Le pas-à-pas de chaque connexion, pour l'équipe technique et les partenaires, est dans [docs/connecter-les-solutions.md](docs/connecter-les-solutions.md).

## Prochaines étapes

- Comptes et rôles pour les institutions et les éditeurs (chaque éditeur ne voit que ses données, plus les tendances globales).
- Hébergement en ligne (avec migrations de base de données via Alembic).
- Projections et scénarios à 5 ans (section 3.9.1 du dossier).
- Connecteur pour l'outil de fiches de la ligne verte, une fois connu (KoboToolbox, DHIS2...).
