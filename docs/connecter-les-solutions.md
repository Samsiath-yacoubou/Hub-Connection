# Connecter les solutions au hub

Ce guide est destiné à l'équipe technique du projet et aux équipes techniques des partenaires (ligne verte, éditeurs de chatbots et d'applications).

Toutes les connexions se créent dans l'interface, onglet **Solutions connectées → Connecter une solution**. Il suffit de choisir un **Modèle** : type, mode et configuration se remplissent tout seuls.

Les secrets ne sont jamais écrits dans la configuration. On écrit `${NOM_VARIABLE}`, et la valeur est mise dans le fichier `.env` du hub.

---

## 1. Ligne verte : écoute et traduction en direct

Pendant l'appel, le standard de la ligne verte envoie au hub une **copie du son, en direct**. Voici ce qui se passe ensuite :

1. Le hub découpe la parole en phrases, à chaque silence ou toutes les 8 secondes au plus.
2. Chaque phrase part aussitôt à l'**API de langue**, qui la transcrit et la traduit en français.
3. La traduction s'affiche dans l'onglet **Appels en direct**. La conseillère et la superviseure peuvent ainsi suivre un appel en fon, en yoruba, etc.
4. À la fin, l'appel est enregistré (audio chiffré, transcription, traduction), puis classé automatiquement. **Personne n'a rien à saisir.**

Seule la parole de l'appelante est conservée et analysée. Celle de la conseillère est traduite à l'écran mais n'est pas stockée.

**Consentement.** Le message d'accueil de la ligne verte doit annoncer l'écoute et la traduction automatiques. Le standard n'envoie l'appel au hub que si l'appelante n'a pas refusé.

### Brancher le standard

Il faut d'abord créer la source dans l'interface (modèle « Ligne verte ») et récupérer sa clé API.

| Standard de la ligne verte | Branchement |
|---|---|
| **Asterisk / FreePBX** (le plus courant) | Dans le `.env` du hub : `HUB_AUDIOSOCKET_PORT=9092`, `HUB_AUDIOSOCKET_SOURCE=<nom exact de la source>` et `HUB_AUDIOSOCKET_IPS=<IP du serveur Asterisk>`. Dans le plan de numérotation, après le message d'accueil : `AudioSocket(<uuid de l'appel>,<hub>:9092)`. Pour écouter sans couper la conversation, passer par une branche d'écoute (ChanSpy ou « snoop » de l'ARI). |
| **Twilio** | Dans le TwiML : `<Start><Stream url="wss://<hub>/v1/appels/twilio" track="both_tracks">`, avec `<Parameter name="cle" value="hub_…"/>` et `<Parameter name="consentement" value="true"/>`. Les deux voix arrivent séparément. |
| **FreeSWITCH, Asterisk récent, autre logiciel** | WebSocket `wss://<hub>/v1/appels/flux`, avec le protocole générique ci-dessous. |
| **Le standard ne sait pas envoyer le son en direct** | En dépannage, il envoie l'enregistrement à la fin de l'appel sur `POST /v1/audio`. La traduction arrive alors juste après l'appel. |

**Protocole générique (WebSocket `/v1/appels/flux`)**

1. Premier message, en JSON :

   ```json
   {"type": "debut", "cle": "hub_…", "id_appel": "…", "consentement": true,
    "langue": "fon", "format": {"encodage": "pcm16", "frequence": 8000},
    "appelant": "+229…", "zone": "Zou"}
   ```

   - `encodage` vaut `pcm16` (16 bits, little-endian) ou `mulaw` (G.711).
   - `langue` est facultatif : c'est une indication pour l'API de langue.
   - `appelant` est pseudonymisé par le hub.
2. Le son : soit des trames binaires (une seule piste avec les deux voix), soit des messages JSON `{"type": "audio", "piste": "appelante" | "conseillere", "donnees": "<base64>"}` pour séparer les voix. Cette seconde option est **recommandée**.
3. `{"type": "fin"}`, ou simple fermeture de la connexion.

En retour, le hub envoie `{"type": "segment", ...}` pour chaque phrase (transcription et traduction), puis `{"type": "fin", "message_id": ..., "categorie": ...}`.

### Ce que l'API de langue doit accepter

Les phrases arrivent **une par une**, au fil de l'appel. C'est la même adresse que pour un fichier complet (`HUB_LANGUE_API_URL`) :

```
POST <HUB_LANGUE_API_URL>     (multipart)
  fichier      = phrase au format WAV (mono, 16 bits, 8 kHz pour le téléphone)
  langue       = indication (fon, yo…) ou vide
  langue_cible = fr
  appel_id, sequence, piste   (pour garder le contexte de l'appel)
→ {"langue": "fon", "transcription": "…", "traduction": "…"}
```

Si votre API fonctionne autrement (format, flux continu), seules deux fonctions sont à adapter : `Gestionnaire.traduire` dans `app/appels/moteur.py` et `_appeler` dans `app/pipeline/langue.py`.

Si l'API de langue n'est pas joignable pendant un appel, l'appel est quand même enregistré. Il sera traduit en entier plus tard, avec le bouton « Relancer les messages en attente ».

### Brancher l'API langue d'EnariLab

Documentation : https://enarilab.xyz/developpeurs (demande d'accès sur `/developpeurs/acces`). Dans le `.env` :

```
HUB_LANGUE_API_TYPE=enarilab
HUB_LANGUE_API_URL=https://<adresse communiquée avec la clé>
HUB_LANGUE_API_CLE=enl_...
```

Ce que le hub fait alors, et ce qu'il faut savoir :

- **La langue doit être connue** (`fon`, `yo`/`yor`, `ewe`, `bba`, `wwa`, `ddn`, `tbz`, `fr`…). L'API ne la devine pas : un message sans langue reste `en_attente`.
- **Le texte gardé est anonymisé** par l'API (numéros, courriels, noms annoncés) : le hub ne conserve jamais la transcription brute.
- **Serveur éteint, en pause ou saturé** (502, 503, 429, aucune réponse) : le message reste `en_attente` et se relance plus tard. Une clé refusée (401) est une vraie erreur.
- **Baatonum, waama, dendi, ditammari, mina, natemba, yom** : transcrits mais pas traduits. Le message passe en `erreur` avec le motif `langue_sans_traduction` : une personne doit le traiter.
- **Classes ABMS** : la réponse contient les classes C1 à C6 et l'indicateur d'urgence ; ils sont rangés dans `message.extra["enarilab"]`, sans toucher au classement par catégories du hub.
- **Limites** : 30 secondes d'audio par appel, 60 appels par minute et par clé par défaut (à relever pour les appels en direct : une phrase = un appel).
- Appels en direct : chaque phrase est envoyée avec `source=ligne_verte`, `canal=telephone` et son identifiant d'appel.

### Démonstration sans la vraie API de langue

```powershell
# Terminal 1 : API de langue SIMULÉE (phrases préparées, ne comprend pas le son)
uvicorn demo.fausse_api_langue:app --port 8100
# Terminal 2 : le hub, branché sur la simulation
$env:HUB_LANGUE_API_URL = "http://127.0.0.1:8100/traiter"; uvicorn app.main:app --port 8000
# Terminal 3 : un appel simulé (clé d'une source ligne verte), à suivre dans « Appels en direct »
python demo/simuler_appel.py hub_…
```

### Autres entrées pour la ligne verte

- L'onglet **Fiche d'appel** reste disponible si une conseillère veut compléter un appel. La préoccupation qu'elle note sert à mesurer la fiabilité de l'IA.
- Un export Excel ou CSV peut aussi être déposé sur `POST /v1/fichier`.

---

## 2. Chatbots WhatsApp

Un chatbot WhatsApp tourne toujours sur une plateforme intermédiaire. Il faut demander à l'éditeur du chatbot laquelle il utilise.

### API WhatsApp de Meta (modèle « Chatbot WhatsApp (API Meta) »)

1. Créer la source avec ce modèle. Le hub affiche l'**adresse du webhook**, du type `https://<hub>/v1/webhooks/meta?cle=hub_…`.
2. Dans le tableau de bord développeur de Meta, rubrique WhatsApp → Configuration → Webhook :
   - **URL de rappel** : l'adresse affichée par le hub ;
   - **Jeton de vérification** : la valeur de `meta_verify_token` dans la configuration de la source (à changer) ;
   - **Champ à suivre** : `messages`.
3. Dans le `.env` du hub, ajouter :
   - `META_APP_SECRET`, qui sert à vérifier la signature de chaque notification ;
   - `WHATSAPP_TOKEN`, qui sert à récupérer les notes vocales.

Meta n'accepte pas d'en-tête personnalisé, c'est pourquoi la clé est dans l'adresse. La signature `X-Hub-Signature-256` garantit que la notification vient bien de Meta.

### Turn.io (modèle « Chatbot Turn.io »)

1. Créer la source, puis copier l'adresse `https://<hub>/v1/webhooks/turn` dans Turn.io → Settings → API & Webhooks, avec l'en-tête `X-API-Key`.
2. Dans le `.env` du hub, ajouter :
   - `TURN_SECRET` (signature `X-Turn-Hook-Signature`) ;
   - `TURN_TOKEN` (notes vocales).

### RapidPro / TextIt

Deux possibilités :

- **Webhook** : dans le flux du chatbot, ajouter une action « Appeler un webhook » (POST) vers `https://<hub>/v1/webhooks/rapidpro`, avec l'en-tête `X-API-Key`.
- **Lecture par API** : modèle « RapidPro / TextIt (lecture par API) ». Il faut renseigner `url` et `RAPIDPRO_TOKEN` (Paramètres du compte → Jeton d'API). Le hub lit les nouveaux messages toutes les 5 minutes.

### Règles communes aux chatbots

- **Consentement** : le chatbot doit informer les utilisatrices dès le premier message. La configuration `valeurs_par_defaut.consentement: true` atteste que l'éditeur s'en charge.
- **Données personnelles** : le numéro de téléphone est pseudonymisé. Le nom du profil WhatsApp n'est jamais stocké.
- **Contenus ignorés** : images, autocollants, localisations, accusés de lecture.

---

## 3. Applications et plateformes d'information

- **L'application envoie ses données** : `POST /v1/messages`, au format commun ou à son propre format. Dans le second cas, on configure un **mapping** (voir le README).
- **L'application expose une API** : modèle « API REST générique ».
- **Pas d'API** : import CSV ou JSON sur `POST /v1/fichier`.

---

## 4. Programme Ambassadrices (Facebook)

### Ce que l'équipe doit faire une seule fois : créer l'application Meta

1. Sur **developers.facebook.com**, avec le compte de l'ABMS : *Créer une application* → type **Entreprise**.
2. Ajouter le produit **Facebook Login for Business**.
3. Dans « URI de redirection OAuth valides », ajouter `https://<adresse-publique>/oauth/facebook/retour`.
4. Demander les autorisations `pages_show_list`, `pages_read_engagement` et `pages_read_user_content`.
   - En mode développement, elles fonctionnent pour les comptes ajoutés comme testeurs de l'application.
   - Pour toutes les ambassadrices, il faut passer l'**examen de l'application** par Meta. Prévoir quelques semaines, une vidéo de démonstration et la politique de confidentialité.
5. Copier l'identifiant et la clé secrète de l'application dans le `.env` : `META_APP_ID` et `META_APP_SECRET`.
6. En production, renseigner `HUB_URL_PUBLIQUE` et `HUB_URL_INTERFACE` avec l'adresse **https** du hub.

### Déroulement pour une ambassadrice

1. L'équipe crée l'invitation (onglet **Ambassadrices**) et lui envoie son lien personnel.
2. Elle lit le texte de consentement et donne son accord.
3. **Page Facebook** : elle clique sur « Connecter avec Facebook » et se connecte **sur le site de Facebook**.
   - Le hub ne voit jamais son mot de passe.
   - Il lit ensuite les commentaires publics liés à la contraception sous ses publications.
4. **Historique** : elle télécharge elle-même ses données Facebook au format JSON et dépose l'archive .zip.
   - L'archive est analysée **dans son navigateur**.
   - Les messages privés sont exclus sans être ouverts.
   - Seuls les éléments liés à la contraception sont proposés. Elle relit, décoche ce qu'elle veut, puis envoie.
5. Elle peut **tout retirer** à tout moment. Ses données sont alors supprimées et ses pages déconnectées.

**Pourquoi pas les identifiants et mots de passe ?** Les conditions de Meta l'interdisent, et les comptes seraient bloqués. On aurait aussi accès à toute la vie privée (messages, amis), sans pouvoir la filtrer. Et le hub deviendrait une cible, puisqu'il détiendrait les mots de passe de militantes.
