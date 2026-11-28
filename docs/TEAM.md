# Organisation de l'équipe (proposition initiale, à adapter aux compétences réelles)

| Membre | Rôle | Responsabilités | Livrables |
|---|---|---|---|
| **Ikram** | Data Engineering & NLP | prétraitement darija/arabizi, détection de langue, sentiment, ABSA, topics, évaluation, poids + loaders, intégration des résultats NLP | modèles entraînés dans `nlp/weights/`, `metadata.json` avec métriques, jeu annoté, rapport d'évaluation |
| **Asmae** | Backend & API | FastAPI, authentification, entreprises, endpoints, intégration NLP, erreurs, sécurité | API documentée (Swagger), tests d'autorisation |
| **Maroui** | Frontend React | landing, auth, onboarding, dashboard, explorer, graphiques, intégration API, interface admin (avec Asmae) | pages connectées, responsive, tests Vitest |
| **Assiya** | Data / BD / QA | modèle relationnel, PostgreSQL, migrations, validation et qualité des données, imports, Docker, documentation, tests d'intégration | migrations, `docker-compose`, jeux de test, checklist QA |
Tous : intégration et tests finaux.

## Dépendances
Schéma BD (Assiya) → API (Asmae) → pages (Maroui). Jeu annoté (Ikram) → modèles → intégration loader. Les **baselines livrées permettent de ne bloquer personne** : le front, l'API et la BD fonctionnent déjà sans poids.

## Parallélisable dès maintenant
Annotation + entraînement (Ikram) ‖ revue sécurité/API (Asmae) ‖ polissage UI, traductions, états vides (Maroui) ‖ données de test, CI, Docker, QA (Assiya).

## Planning accéléré (J = jours restants avant la deadline)
* **J-7 → J-5** : prise en main du code livré, jeu annoté (≥ 1 000 avis, 3 classes, toutes les langues), exécution des tests, correctifs d'intégration.
* **J-5 → J-3** : entraînement sentiment (script fourni) + évaluation ; lexiques ABSA enrichis ; revue sécurité ; relecture UI.
* **J-3 → J-2** : branchement des poids, ré-analyse, vérification des métriques affichées, tests de bout en bout sur données réelles.
* **J-2 → J-1** : documentation, captures, répétition de la démo. **J** : démo.

## Critères d'acceptation
1. Inscription → connexion → onboarding → import CSV → analyse → dashboard alimenté, sans erreur.
2. Deux entreprises ne voient jamais les données l'une de l'autre (tests d'isolation verts).
3. Import PDF/DOCX/XLSX validé avec rapport (doublons, rejets).
4. Aucun modèle présenté comme entraîné s'il ne l'est pas ; versions tracées par analyse.
5. Métriques d'un modèle entraîné : Accuracy / Macro-F1 mesurées sur un jeu de test **non vu** et documentées.
6. `docker compose up` démarre l'ensemble ; `pytest` et `npm test` verts ; CI verte.
