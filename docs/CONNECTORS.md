# Connecteurs externes

## Ã‰tat rÃ©el

| Connecteur | OAuth | Collecte / Consultation | Remarques |
|---|---|---|---|
| **Google Business Profile** | ImplÃ©mentÃ© | Collecte implÃ©mentÃ©e (avis) | NÃ©cessite l'approbation Google Business Profile API + identifiants OAuth |
| **Google Maps â€“ Places API** | Non (clÃ© API) | Consultation directe (live) | NÃ©cessite une clÃ© Google Maps Platform avec Places API (New) activÃ©e ; aucun stockage durable du contenu des avis |
| **Google Maps Reviews â€“ Apify** | Non (token API) | BloquÃ© par dÃ©faut (garde-fou droits) | Connecteur indÃ©pendant. NÃ©cessite `APIFY_API_TOKEN` + validation explicite des droits avant toute collecte/export rÃ©elle |
| Facebook Pages | Non | Non | Interface conservÃ©e, bouton dÃ©sactivÃ© |
| Instagram | Non | Non | Interface conservÃ©e, bouton dÃ©sactivÃ© |
| TikTok | Non | Non | Interface conservÃ©e, bouton dÃ©sactivÃ© |

Aucune connexion ni collecte n'est simulÃ©e. Sans identifiants serveur, `GET /connectors` renvoie `not_configured` et les routes Google Business Profile rÃ©pondent `409`. Le connecteur Places API rÃ©pond `409` quand `GOOGLE_MAPS_API_KEY` est absente.

## Google Business Profile â€” architecture

```
frontend/src/pages/Connectors.tsx
        â”‚  1. GET /connectors/google_maps/oauth/start  (JWT, admin)
        â–¼
Google OAuth 2.0  â”€â”€ consentement â”€â”€â–º  GET /connectors/google_maps/oauth/callback
                                              â”‚ state anti-CSRF (hachÃ©, usage unique)
                                              â–¼
                                   connector_credentials (jetons chiffrÃ©s)
                                              â”‚
        â”Œâ”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”¼â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”
        â–¼                                     â–¼                              â–¼
GET .../locations                    POST .../sync                  POST .../oauth/disconnect
(comptes + Ã©tablissements)      (BackgroundTasks + verrou DB)      (rÃ©vocation + purge locale)
        â”‚                                     â”‚
        â–¼                                     â–¼
data_source_locations              avis normalisÃ©s â†’ feedbacks (dÃ©duplication external_id)
                                              â”‚
                                              â–¼
                                   pipeline NLP existant (run_analysis)
```

### Flux OAuth

1. `GET /api/v1/connectors/google_maps/oauth/start` (rÃ´le admin) gÃ©nÃ¨re un `state` alÃ©atoire, stockÃ© **hachÃ©** dans `oauth_states` avec expiration (10 min) et renvoie l'URL d'autorisation Google.
2. Le navigateur est redirigÃ© vers Google avec les scopes stricts `https://www.googleapis.com/auth/business.manage`, `access_type=offline` et `prompt=consent` (pour obtenir un refresh token).
3. Google rappelle `GET /api/v1/connectors/google_maps/oauth/callback?code=...&state=...`. Le callback est public par nÃ©cessitÃ©, mais :
   - le `state` est vÃ©rifiÃ©, Ã  usage unique, non expirÃ©, liÃ© Ã  l'entreprise et Ã  l'utilisateur ;
   - l'entreprise doit toujours Ãªtre active et l'utilisateur toujours membre ;
   - aucun identifiant d'entreprise n'est acceptÃ© depuis l'URL.
4. Les jetons sont Ã©changÃ©s cÃ´tÃ© serveur puis **chiffrÃ©s** (Fernet, clÃ© dÃ©rivÃ©e de `TOKEN_ENCRYPTION_KEY` ou `SECRET_KEY`) dans `connector_credentials`. Ils ne sont jamais renvoyÃ©s par l'API.
5. Le callback redirige vers `/app/connectors?google=connected` ou `?google=error&reason=...`.

### Ã‰tablissements

- `GET /api/v1/connectors/google_maps/locations?refresh=true`
  - `GET https://mybusinessaccountmanagement.googleapis.com/v1/accounts` (pagination, 20/page) ;
  - `GET https://mybusinessbusinessinformation.googleapis.com/v1/{account}/locations?readMask=name,title,storefrontAddress,metadata` (pagination, 100/page) ;
  - upsert dans `data_source_locations` (identifiant externe = `accounts/{id}/locations/{id}`).
- `POST /api/v1/connectors/google_maps/locations/{id}/select` avec `{"selected": true|false}`.
- Plusieurs Ã©tablissements peuvent Ãªtre sÃ©lectionnÃ©s ; la synchronisation traite tous les Ã©tablissements sÃ©lectionnÃ©s.

### Collecte des avis

- `POST /api/v1/connectors/google_maps/sync` (rÃ´le admin), corps optionnel `{"run_analysis": true}`.
- Un seul run `running` par entreprise et connecteur : index unique partiel en base (`uq_connector_sync_running`) â†’ `409` en cas de concurrence.
- ExÃ©cution via `BackgroundTasks` (pas de Celery/Redis dans le projet), avec sa propre session SQLAlchemy.
- `GET https://mybusiness.googleapis.com/v4/{location}/reviews?pageSize=50&orderBy=updateTime desc` avec pagination `pageToken`.
- Retry limitÃ© sur `429`/`5xx` (respect de `Retry-After`), rafraÃ®chissement du jeton sur `401`, erreurs `403` explicites (projet non approuvÃ© / quota `0 QPM`).
- Champs normalisÃ©s : `external_id` (nom de ressource de l'avis), `author_name`, `original_text`, `rating` (enum `ONE..FIVE` â†’ 1..5), `feedback_date` (`createTime`), `business_id` (Ã©tablissement), `source_metadata` (updateTime, rÃ©ponse du gÃ©rant, mÃ©dias).
- Un avis sans commentaire est conservÃ© avec `original_text = ""` et `status = "no_text"` : **aucun texte n'est inventÃ©** ; il est exclu du pipeline NLP.
- DÃ©duplication par `(company_id, source, external_id)` via index unique partiel. Les avis existants sont mis Ã  jour (texte/note), jamais supprimÃ©s.
- L'ancienne contrainte globale `UNIQUE(company_id, text_hash)` est remplacÃ©e par un index partiel limitÃ© aux imports `manual`, pour ne pas confondre deux avis Google identiques.

### DÃ©connexion

`POST /api/v1/connectors/google_maps/oauth/disconnect` : rÃ©vocation best-effort auprÃ¨s de Google, suppression des jetons, statut `not_connected`, dÃ©sÃ©lection des Ã©tablissements. Les avis dÃ©jÃ  collectÃ©s sont conservÃ©s.

## Variables d'environnement

```ini
# Google Business Profile (OAuth)
GOOGLE_CLIENT_ID=...
GOOGLE_CLIENT_SECRET=...
GOOGLE_REDIRECT_URI=http://localhost:8000/api/v1/connectors/google_maps/oauth/callback
TOKEN_ENCRYPTION_KEY=...   # python -c "import secrets;print(secrets.token_urlsafe(48))"
FRONTEND_URL=http://localhost:5173

# Google Maps Platform â€” Places API (New), clÃ© serveur uniquement
GOOGLE_MAPS_API_KEY=...
GOOGLE_PLACES_TIMEOUT_SECONDS=15
```

En Docker Compose, l'URL de callback GBP doit Ãªtre accessible depuis le navigateur : utilisez l'URL publique du backend, pas `http://backend:8000`.

Le fichier `.env` est injectÃ© dans le conteneur backend via `env_file` (docker-compose.yml). AprÃ¨s modification, **recrÃ©ez** le conteneur â€” un simple `restart` ne relit pas les variables :

```powershell
docker compose up -d --force-recreate backend
```

`GET /api/v1/connectors` expose `credentials_configured`, `oauth_available`, `missing_env` (noms uniquement, jamais les valeurs) et `oauth_redirect_uri`. L'interface s'appuie sur ces champs : bouton Â« Connecter Google Â» dÃ©sactivÃ© + instructions si `missing_env` n'est pas vide, bouton actif sinon.

## Configuration Google Cloud Console

1. CrÃ©er/sÃ©lectionner un projet Google Cloud.
2. Activer **Google Business Profile API** (et les API Account Management / Business Information nÃ©cessaires).
3. Configurer l'Ã©cran de consentement OAuth (type externe, e-mail d'assistance, domaine, politique de confidentialitÃ©).
4. CrÃ©er des identifiants **OAuth client ID** de type Â« Application Web Â».
5. Ajouter l'URI de redirection autorisÃ©, identique Ã  `GOOGLE_REDIRECT_URI`.
6. Demander l'accÃ¨s Ã  la Business Profile API via le formulaire officiel. Le quota `0 QPM` indique un projet non approuvÃ© ; `300 QPM` indique un accÃ¨s accordÃ©. **Il n'existe pas de sandbox** pour cette API.
7. L'utilisateur qui connecte son compte doit Ãªtre propriÃ©taire ou gestionnaire des fiches Google Business Profile concernÃ©es.

## Google Maps â€“ Places API (New) â€” consultation directe

Ce connecteur est **indÃ©pendant** de Google Business Profile OAuth. Il utilise une clÃ© API serveur (`GOOGLE_MAPS_API_KEY`) et n'utilise pas `ConnectorCredential`, pas d'OAuth utilisateur, ni les routes GBP.

### Principe Option A (validÃ©)

- **Consultation en direct** : les rÃ©sultats de recherche et les avis sont rÃ©cupÃ©rÃ©s Ã  la demande auprÃ¨s de Google Places API (New).
- **Aucun stockage durable du contenu des avis** : texte, note, date, auteur, photo auteur, liens d'avis ne sont pas persistÃ©s en PostgreSQL.
- **Seul identifiant autorisÃ© stockÃ©** : le `place_id` sÃ©lectionnÃ© peut Ãªtre stockÃ© dans `data_sources.config.selected_place_id` (DataSource `kind=google_places`) lors de l'action Â« Consulter les avis Â». C'est un identifiant de lieu, exempt des restrictions de cache de contenu Google.
- **SÃ©mantique Â« Consulter / Importer Â»** : l'endpoint `POST /api/v1/connectors/google_places/{place_id}/import-reviews` effectue une consultation temporaire. Il ne crÃ©e aucune ligne `Feedback` et ne doit pas Ãªtre prÃ©sentÃ© comme un import durable.
- **Pas de mÃ©lange avec GBP** : les avis Places ne sont pas injectÃ©s dans `/app/reviews`, qui reste alimentÃ©e par les avis GBP stockÃ©s (`source=google_maps`).

### Endpoints backend

| MÃ©thode | Route | RÃ´le | Description |
|---|---|---|---|
| GET | `/api/v1/connectors/google_places/status` | authentifiÃ© | Ã‰tat de configuration, politique de stockage, `selected_place_id` |
| POST | `/api/v1/connectors/google_places/search` | authentifiÃ© | Recherche textuelle (`query`, `city` optionnelle) via Places Text Search (New) |
| GET | `/api/v1/connectors/google_places/{place_id}` | authentifiÃ© | DÃ©tails + jusqu'Ã  5 avis en direct |
| POST | `/api/v1/connectors/google_places/{place_id}/import-reviews` | admin | Consultation temporaire : renvoie les avis live et stocke uniquement `selected_place_id` |

Toutes les requÃªtes Google utilisent `X-Goog-Api-Key` et `X-Goog-FieldMask` cÃ´tÃ© serveur. La clÃ© API n'est jamais exposÃ©e au frontend.

### Limites Places API

- Jusqu'Ã  **5 avis** par Ã©tablissement (limite API). L'UI et le backend plafonnent Ã  5.
- Les avis sont des donnÃ©es Google : afficher l'attribution requise (logo/mention Google Maps), nom auteur, lien auteur/photo si fournis, lien Google Maps, et option de signalement (`flagContentUri`) lorsque disponible.
- Pas de stockage durable du contenu des avis (conformitÃ© politique Google Places content caching). Le `place_id` peut Ãªtre conservÃ©.
- Les rÃ©sultats dÃ©pendent de la couverture Google Maps et des paramÃ¨tres de langue/rÃ©gion (`languageCode=fr`, `regionCode=MA` par dÃ©faut).

### Configuration Google Cloud / Maps Platform

1. CrÃ©er/sÃ©lectionner un projet Google Cloud avec facturation activÃ©e.
2. Activer **Places API (New)** (et l'API Maps Platform requise par votre projet).
3. CrÃ©er une **clÃ© API** dans Â« APIs & Services > Credentials Â».
4. Restreindre la clÃ© :
   - restriction d'application : IP serveur/backend (recommandÃ©) ou au minimum pas de restriction navigateur pour cette clÃ© ;
   - restriction d'API : limiter Ã  **Places API (New)**.
5. DÃ©finir `GOOGLE_MAPS_API_KEY` dans `.env` (ne jamais commiter la valeur rÃ©elle).
6. RecrÃ©er le backend : `docker compose up -d --force-recreate backend`.
7. VÃ©rifier `GET /api/v1/connectors/google_places/status` avec un utilisateur authentifiÃ© : `configured=true`, `missing_env=[]`.

`.env.example` contient des placeholders ; `.env` rÃ©el reste hors git.

## Google Maps Reviews â€“ Apify â€” fournisseur externe (garde-fou droits)

Connecteur **indÃ©pendant** des connecteurs Google existants. Aucun scraping navigateur (pas de Selenium/Playwright). Token Apify cÃ´tÃ© serveur uniquement.

### Garde-fou droits (obligatoire)

- `APIFY_ALLOW_GOOGLE_REVIEWS_COLLECTION=false` par dÃ©faut.
- Tant que ce flag n'est pas explicitement validÃ© Ã  `true`, les endpoints de collecte/rÃ©sultats/export renvoient **403**.
- Le paiement Apify ne vaut pas autorisation automatique de rÃ©utiliser des donnÃ©es Google Maps. Avant activation, vÃ©rifier explicitement : conditions Apify, conditions Google Maps/Google, droits de stockage PostgreSQL, export CSV, analyse NLP, redistribution/usage commercial.
- Si droits non Ã©tablis : **pas de collecte rÃ©elle, pas d'enregistrement durable des avis, pas d'export CSV rÃ©el**.

### Variables d'environnement

```ini
APIFY_API_TOKEN=            # serveur uniquement, jamais exposÃ© frontend
APIFY_ACTOR_ID=eRE62A9SG55MOA3Rk (keklik/google-maps-reviews-scraper)
APIFY_API_TIMEOUT_SECONDS=60
APIFY_ALLOW_GOOGLE_REVIEWS_COLLECTION=false  # garder false tant que droits non validÃ©s
```

AprÃ¨s modification : `docker compose up -d --force-recreate backend` (ne pas utiliser `restart`).

### Endpoints backend

| MÃ©thode | Route | RÃ´le | Description |
|---|---|---|---|
| GET | `/api/v1/connectors/apify/status` | authentifiÃ© | Statut config, droits, actor, dernier run (metadata) |
| POST | `/api/v1/connectors/apify/runs` | admin | Lance un run Apify (bloquÃ© 403 si droits non validÃ©s) |
| GET | `/api/v1/connectors/apify/runs/{run_id}` | authentifiÃ© | Statut d'exÃ©cution (metadata) |
| GET | `/api/v1/connectors/apify/runs/{run_id}/results` | authentifiÃ© | RÃ©sultats normalisÃ©s en direct (bloquÃ© 403 si droits non validÃ©s) |
| GET | `/api/v1/connectors/apify/runs/{run_id}/export.csv` | admin | Export CSV compatible import existant (bloquÃ© 403 si droits non validÃ©s) |

### Flux prÃ©vu (quand droits validÃ©s)

1. Admin configure `APIFY_API_TOKEN` et valide les droits, puis met `APIFY_ALLOW_GOOGLE_REVIEWS_COLLECTION=true`.
2. Depuis Connecteurs > Google Maps Reviews â€“ Apify, saisir URL Google Maps (ou identifiant).
3. Backend lance l'acteur Apify configurÃ© (`APIFY_ACTOR_ID`).
4. UI affiche le statut du run et les rÃ©sultats normalisÃ©s en direct.
5. Admin tÃ©lÃ©charge le CSV (compatible import existant).
6. Admin importe le CSV via Data Sources / Import CSV existant.
7. Les avis importÃ©s sont stockÃ©s dans `feedbacks` avec provenance `source=apify_google_maps`, `external_id`, `author_name`, `business_id`.

### CompatibilitÃ© import CSV

Le format CSV Apify exportÃ© utilise les colonnes : `review_text,rating,review_date,author,source,external_review_id,business_name,place_id,review_url`. Le flux d'import existant a Ã©tÃ© Ã©tendu de faÃ§on compatible pour mapper `author`, `external_id`/`external_review_id`, `business_name` et accepter la source `apify_google_maps`. La dÃ©duplication utilise `external_id` quand prÃ©sent.

### Limites

- Droits Google Maps/Apify non Ã©tablis par dÃ©faut : collecte/export rÃ©el dÃ©sactivÃ©.
- DÃ©pendance Ã  la disponibilitÃ© et au schÃ©ma de l'acteur Apify.
- Les rÃ©sultats Apify sont fournis par un tiers ; vÃ©rifier qualitÃ©, complÃ©tude et conformitÃ© avant usage production.
- Pas de stockage durable des rÃ©sultats dans le connecteur Apify ; le stockage durable se fait uniquement via le flux d'import CSV existant aprÃ¨s validation.

## DÃ©pannage : `relation "connector_credentials" already exists`

**Cause** : `Base.metadata.create_all()` Ã©tait appelÃ© au dÃ©marrage FastAPI. Il a pu crÃ©er les tables du connecteur sans faire avancer `alembic_version`, qui restait Ã  `0001`. La migration `0002` Ã©chouait alors sur `CREATE TABLE connector_credentials`.

**Correctif appliquÃ©** :
- `create_all()` est dÃ©sormais limitÃ© Ã  SQLite / `AUTO_CREATE_SCHEMA=true` (jamais en production PostgreSQL) ;
- la migration `0002` est **idempotente et rÃ©paratrice** : elle vÃ©rifie chaque table, colonne, FK et index avant de le crÃ©er. Elle ne supprime aucune donnÃ©e et Ã©choue explicitement si des doublons empÃªchent un index unique.

**Diagnostic en lecture seule** (PowerShell) :
```powershell
docker compose exec db psql -U voc -d voc -c "SELECT version_num FROM alembic_version;"
docker compose exec db psql -U voc -d voc -c "SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY 1;"
docker compose exec db psql -U voc -d voc -c "SELECT column_name FROM information_schema.columns WHERE table_name='feedbacks' ORDER BY ordinal_position;"
```

**RÃ©paration** (aucune suppression de volume ni de donnÃ©es) :
```powershell
docker compose build backend
docker compose run --rm backend alembic upgrade head
docker compose run --rm backend alembic current   # doit afficher 0002 (head)
docker compose up -d
```

## Limites connues

- L'API ne permet pas d'extraire les avis publics de n'importe quel Ã©tablissement : uniquement les fiches auxquelles le compte OAuth a accÃ¨s.
- Pas de scraping, pas de contournement des quotas.
- Les avis sont collectÃ©s Ã  la demande (bouton) ; aucune planification automatique n'est activÃ©e.
- Les connecteurs Facebook/Instagram/TikTok restent non implÃ©mentÃ©s et dÃ©sactivÃ©s dans l'interface.
