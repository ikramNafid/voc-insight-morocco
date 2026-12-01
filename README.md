# VoC Insight Morocco

Plateforme SaaS B2B de **Voice of Customer** : les entreprises importent leurs avis clients (CSV, Excel, PDF, Word) et obtiennent sentiment, sentiment **par aspect** (ABSA), sujets récurrents, évolution, alertes statistiques et recommandations. Prévue pour la **Darija, l'Arabizi, l'arabe, le français et l'anglais**. Multi-entreprises (multi-tenant), deux espaces : **Entreprise** et **Super Admin**.

> **Statut honnête des modèles.** Aucun modèle n'est entraîné dans ce dépôt. Le pipeline utilise des **baselines à base de lexiques/règles**, étiquetées `baseline` dans l'interface, l'API et la base. Les emplacements, loaders, évaluateurs et un script d'entraînement sont prêts pour recevoir vos modèles (voir `docs/NLP.md`).

## Stack
Frontend : React 18, TypeScript, Vite, Tailwind, composants de style shadcn/ui (Radix), React Router, Axios, TanStack Query, Recharts, Lucide.
Backend : Python 3.12, FastAPI, Pydantic, SQLAlchemy 2, Alembic, PostgreSQL, JWT, bcrypt, Pandas/NumPy, scikit-learn.
Infra : Docker, Docker Compose, GitHub Actions, Pytest, Vitest.

## 1. Prérequis
Docker + Docker Compose **ou** (manuel) Python 3.12, Node 20+, PostgreSQL 14+. OCR optionnel : Tesseract (+ `pip install pytesseract`).

## 2–4. Installation, variables d'environnement, Docker Compose
```bash
cp .env.example .env        # puis éditez SECRET_KEY, POSTGRES_PASSWORD, SUPERADMIN_PASSWORD
docker compose up --build
```
Application : http://localhost:8080 · API / Swagger : http://localhost:8000/docs · Santé : http://localhost:8000/health
Le conteneur backend exécute `alembic upgrade head` avant de démarrer. Le Super Admin est créé au démarrage depuis `SUPERADMIN_EMAIL` / `SUPERADMIN_PASSWORD`.

## 5. Démarrage manuel du backend
```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export DATABASE_URL=postgresql+psycopg2://voc:voc@localhost:5432/voc   # voir §7
export SECRET_KEY=... SUPERADMIN_PASSWORD=...
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```
## 6. Démarrage manuel du frontend
```bash
cd frontend && npm install && npm run dev      # http://localhost:5173 (proxy /api -> :8000)
```
## 7. PostgreSQL
```sql
CREATE USER voc WITH PASSWORD 'voc' CREATEDB;  CREATE DATABASE voc OWNER voc;
```
## 8. Migrations
`cd backend && alembic upgrade head` (initiale : `alembic/versions/0001_initial_schema.py`). Après modification des modèles : `alembic revision --autogenerate -m "..."`.

## 9. Super Admin
Créé au démarrage depuis les variables d'environnement, **jamais** via l'inscription publique. Pour en créer/mettre à jour un autre :
`python -m app.scripts.create_superadmin --email moi@exemple.ma --password '...'` (10 caractères min.). Connexion via `/login` ; redirection automatique vers `/admin`.
**Changez le mot de passe par défaut avant tout déploiement.**

Données de démonstration **fictives** (optionnel) : `python -m app.scripts.seed_demo` → `demo@voc-demo.ma` / `DemoPass123` (jamais en production).

## 10. Fonctionnement des imports
Page *Data Sources* : (1) envoi → extraction → aperçu + détection des colonnes ; (2) vous validez le mapping (texte, date, source, note, langue) ; (3) traitement en tâche de fond : validation, nettoyage, **dédoublonnage** (dans le fichier et contre la base, par empreinte du texte), dates (formats multiples), valeurs manquantes, **rapport détaillé** (lignes rejetées avec motif).
CSV (encodage et séparateur détectés), XLSX, DOCX (paragraphes + tableaux), PDF (texte ; **OCR** si Tesseract est installé). Un nouvel avis PDF commence après une ligne terminée par une ponctuation de fin de phrase (voir `docs/ARCHITECTURE.md`).
Sécurité : extension + signature (magic bytes) vérifiées, taille limitée (`MAX_UPLOAD_MB`), fichier stocké sous un identifiant interne.

## 11. Pipeline Data / NLP
```
fichier → extraction → validation → nettoyage → dédoublonnage → stockage (texte original conservé)
   → analyse : nettoyage → détection de langue → normalisation (darija / arabizi) → sentiment → ABSA → topics → recommandations → PostgreSQL → dashboard
```
Conservés séparément : texte original, texte normalisé, langue, résultats, **version du modèle**, date d'analyse. Détails : `docs/ARCHITECTURE.md`, `docs/NLP.md`.

## 12. Ajouter vos modèles entraînés
Déposez les poids dans `backend/app/nlp/weights/<tâche>/` (+ `metadata.json`), puis *Admin → Modèles → Recharger les poids* (sans redémarrage). Procédure complète : `docs/NLP.md`.

## 13. Connecteurs externes
**Google Business Profile** : connecteur opérationnel (OAuth 2.0, sélection des établissements, collecte paginée des avis, normalisation, déduplication, chiffrement des jetons). Il reste soumis à l'**approbation de Google** et à la configuration de `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET`. Facebook, Instagram et TikTok restent non implémentés et désactivés dans l'interface. **Aucune connexion n'est simulée.** Voir `docs/CONNECTORS.md`.

## Tests
```bash
cd backend && pytest -q                                   # SQLite par défaut
VOC_TEST_DATABASE_URL=postgresql+psycopg2://voc:voc@localhost:5432/voc_test pytest -q   # sur PostgreSQL
cd frontend && npm test && npm run build
```
## Documentation
`docs/ARCHITECTURE.md` · `docs/NLP.md` · `docs/CONNECTORS.md` · `docs/TEAM.md` (organisation, planning, critères d'acceptation) · `docs/STATUS.md` (ce qui est opérationnel / préparé / connu).
