# Statut du projet

## Opérationnel (testé)
Inscription / connexion / mot de passe oublié (mode dev sans SMTP) / changement de mot de passe · onboarding et paramètres (profil, marque, logo, aspects personnalisés, langues, seuil d'alerte) · rôles Owner/Admin/Analyst et gestion des membres · import CSV/XLSX/DOCX/PDF avec aperçu, mapping, dédoublonnage, rapport · pipeline (nettoyage, langue, normalisation, sentiment, ABSA, topics) · dashboard (KPI, sentiments, tendances jour/semaine/mois, aspects, évolution des aspects, langues, sources, alertes statistiques) · Feedback Explorer (recherche, filtres, tri, pagination, détail, export CSV) · recommandations justifiées · historique, comparaison de deux périodes, pics · espace Super Admin (entreprises, utilisateurs, monitoring, modèles, audit) · isolation multi-tenant.

## Implémenté, en attente d'accès externes
**Connecteur Google Business Profile** (`docs/CONNECTORS.md`) : OAuth 2.0, jetons chiffrés et rafraîchis, sélection des établissements, collecte paginée des avis, normalisation, déduplication idempotente, synchronisation en tâche de fond avec verrou base, interface Connecteurs (connexion, établissements, synchronisation, déconnexion). Validé par 17 tests à transport HTTP simulé ; **les appels réels nécessitent l'approbation de la Google Business Profile API** (`quota 0 QPM` = projet non approuvé, pas de sandbox) et les identifiants OAuth.

## Préparé mais nécessitant des accès externes
Connecteurs Facebook, Instagram, TikTok (non implémentés, boutons désactivés) · envoi réel des e-mails (SMTP) · OCR des PDF scannés (Tesseract).

## En attente de vos poids
Sentiment, détection de langue, ABSA (classifieur d'aspects) : baselines actives, emplacements et loaders prêts (`docs/NLP.md`).

## Vérifications réalisées
* Backend : **39 tests pytest verts** (dont 17 pour le connecteur Google) ; migrations Alembic `0001` + `0002` appliquées sur **PostgreSQL 16** en Docker (`upgrade head` → `downgrade base` → `upgrade head`) ; suite exécutée dans `python:3.12-slim`.
* Frontend : `tsc` sans erreur, 5 tests Vitest, build de production.

## Non vérifié / limites connues
* **`docker compose` (pile complète) n'a pas été exécuté** ; Docker a toutefois servi à lancer la suite pytest (`python:3.12-slim`) et une instance PostgreSQL 16 pour valider les migrations. Les Dockerfiles sont écrits mais non testés de bout en bout.
* **Les appels réels à Google n'ont pas pu être exécutés** : approbation Business Profile API et identifiants OAuth requis ; le connecteur est validé avec un transport HTTP simulé uniquement.
* **L'interface n'a pas été ouverte dans un navigateur** (pas de navigateur disponible) : pas de contrôle visuel ni de test responsive réel ; seuls typage, build et tests unitaires ont été exécutés. Prévoyez une passe visuelle.
* Qualité NLP : baselines lexicales, non évaluées sur un jeu annoté réel ; erreurs attendues (ironie, code-switching, formes rares).
* Tâches de fond dans le processus FastAPI (pas de file de jobs) ; JWT stocké en `localStorage` (acceptable pour un MVP, envisager des cookies httpOnly) ; pas de limitation de débit ni de verrouillage de compte.
* Topic modeling : libellés = mots les plus saillants, parfois peu parlants ; nécessite ≥ 10 feedbacks.
* Le bundle JS dépasse 500 Ko (pas de découpage de code).
