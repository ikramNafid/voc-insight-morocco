# Architecture

## Vue d'ensemble
`frontend/` (React SPA) → `/api/v1` (FastAPI) → PostgreSQL. Les modules NLP (`backend/app/nlp/`) sont indépendants de FastAPI et testables seuls.

```
backend/app/
  api/               routeurs par domaine (auth, companies, imports, feedbacks, dashboard, analysis, connectors, admin) + deps (JWT, rôles)
  core/              config (variables d'environnement), db, sécurité (bcrypt, JWT)
  models/            schéma SQLAlchemy (19 tables)
  schemas/           validation Pydantic
  services/          analysis (orchestration du pipeline), stats (agrégations, alertes), common (audit, seed)
  data_engineering/  extractors (CSV/XLSX/PDF/DOCX), cleaning (validation, dédoublonnage, dates)
  nlp/               preprocessing, language_detection, sentiment, aspect_based_sentiment, topic_modeling, recommendations, model_loader, weights
  integrations/      spécifications des connecteurs (aucune connexion simulée)
  scripts/           create_superadmin, seed_demo, train_sentiment
```

## Multi-tenant
* `company_id` **n'est jamais fourni par le client** : `get_ctx` le déduit de l'appartenance (`company_members`) de l'utilisateur authentifié.
* Toute requête métier filtre par `company_id` (feedbacks, imports, analyses, topics, recommandations, agrégats). Un identifiant d'une autre entreprise renvoie 404.
* Les comptes Super Admin n'ont pas de contexte entreprise (403 sur les routes entreprise) ; l'admin ne voit que des **métadonnées** (pas le texte des feedbacks) ; chaque consultation d'une fiche entreprise est journalisée (`admin.company_view`).
* Rôles : `owner` > `admin` > `analyst`. Analyst : importer/analyser/consulter. Admin : paramètres, membres. Un rôle ne peut pas attribuer un rôle égal ou supérieur au sien.
* Tests : `tests/test_api.py::test_multi_tenant_isolation`, `test_roles_and_members`, `test_admin_space`.

## Pipeline de données
1. **Upload** (`/import/upload`) : extension + magic bytes, taille, extraction, détection des colonnes, aperçu. Aucune écriture de feedback.
2. **Confirm** (`/import/{id}/confirm`) : tâche de fond (`BackgroundTasks`). Nettoyage (texte vide/trop court rejeté avec numéro de ligne), dédoublonnage par SHA-256 du texte normalisé (contrainte unique `(company_id, text_hash)`), dates (mois/jour puis jour/mois), notes numériques, source normalisée.
3. **Analyse** (`/analysis/run` ou après import) : pour chaque feedback en attente : `preprocess` → langue → sentiment → ABSA → écriture de `analysis_results`, `feedback_aspects`. Une ligne en échec est marquée `failed` sans bloquer le lot. Puis topics (TF-IDF + NMF, ≥ 10 feedbacks) et recommandations. L'exécution est tracée dans `analysis_history` avec les **versions de modèles utilisées**.
4. **Dashboard** : agrégations SQL/Pandas filtrées par entreprise.

Limite connue : les tâches de fond tournent dans le processus FastAPI (suffisant pour le MVP). Pour de gros volumes, remplacer par une file (Celery/RQ/Arq) : `services/analysis.run_analysis` est déjà isolée.

## Alertes et recommandations (aucune valeur inventée)
* Alertes : test z de deux proportions, fenêtre récente (7 j) vs référence (28 j), seuil `alert_z` configurable (défaut 2,0), minimum d'échantillon. Sans écart significatif : aucune alerte.
* Recommandations : règles sur les compteurs réels par aspect (≥ 5 mentions) ; chaque recommandation expose ses indicateurs justificatifs.

## Découpage PDF
Blocs séparés par ligne vide ; une entrée se termine à une ligne finissant par `. ! ? … ؟`. Un paragraphe enroulé contenant plusieurs phrases sur des lignes distinctes peut donc être scindé : relisez l'aperçu avant validation.
