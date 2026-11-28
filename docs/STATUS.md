# Statut du projet

## Opérationnel (testé)
Inscription / connexion / mot de passe oublié (mode dev sans SMTP) / changement de mot de passe · onboarding et paramètres (profil, marque, logo, aspects personnalisés, langues, seuil d'alerte) · rôles Owner/Admin/Analyst et gestion des membres · import CSV/XLSX/DOCX/PDF avec aperçu, mapping, dédoublonnage, rapport · pipeline (nettoyage, langue, normalisation, sentiment, ABSA, topics) · dashboard (KPI, sentiments, tendances jour/semaine/mois, aspects, évolution des aspects, langues, sources, alertes statistiques) · Feedback Explorer (recherche, filtres, tri, pagination, détail, export CSV) · recommandations justifiées · historique, comparaison de deux périodes, pics · espace Super Admin (entreprises, utilisateurs, monitoring, modèles, audit) · isolation multi-tenant.

## Préparé mais nécessitant des accès externes
Connecteurs Facebook, Instagram, Google Maps, TikTok (voir `docs/CONNECTORS.md`) · envoi réel des e-mails (SMTP) · OCR des PDF scannés (Tesseract).

## En attente de vos poids
Sentiment, détection de langue, ABSA (classifieur d'aspects) : baselines actives, emplacements et loaders prêts (`docs/NLP.md`).

## Vérifications réalisées
* Backend : 22 tests pytest verts sur SQLite **et** sur PostgreSQL 16 ; migration Alembic initiale appliquée sur PostgreSQL ; démarrage uvicorn et appels live (login, dashboard, admin, 403 inter-espaces, import PDF).
* Frontend : `tsc` sans erreur, 5 tests Vitest, build de production.

## Non vérifié / limites connues
* **Docker / docker compose n'ont pas été exécutés** (pas de Docker dans l'environnement de construction) : Dockerfiles et compose écrits mais non testés.
* **L'interface n'a pas été ouverte dans un navigateur** (pas de navigateur disponible) : pas de contrôle visuel ni de test responsive réel ; seuls typage, build et tests unitaires ont été exécutés. Prévoyez une passe visuelle.
* Qualité NLP : baselines lexicales, non évaluées sur un jeu annoté réel ; erreurs attendues (ironie, code-switching, formes rares).
* Tâches de fond dans le processus FastAPI (pas de file de jobs) ; JWT stocké en `localStorage` (acceptable pour un MVP, envisager des cookies httpOnly) ; pas de limitation de débit ni de verrouillage de compte.
* Topic modeling : libellés = mots les plus saillants, parfois peu parlants ; nécessite ≥ 10 feedbacks.
* Le bundle JS dépasse 500 Ko (pas de découpage de code).
