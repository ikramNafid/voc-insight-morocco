# NLP : modules, baselines et ajout de vos modèles

## État actuel (baselines, **non entraînées**)
| Tâche | Implémentation | Statut |
|---|---|---|
| Détection de langue | heuristique : scripts, lexiques darija/arabizi/français/anglais, chiffres arabizi (3, 7, 9…) | `baseline` |
| Sentiment | lexique multilingue + négation (« pas bon », « ma3jbnich », « ما عجبنيش ») + intensificateurs | `baseline` |
| ABSA | segmentation en propositions (mais / walakin / ولكن…), aspects par lexique + mots-clés personnalisés, sentiment par proposition | `baseline` |
| Topics | TF-IDF + NMF ajustés sur les feedbacks de l'entreprise | `fit_on_demand` |
Les couvertures de lexiques sont **volontairement modestes** : attendez-vous à des erreurs sur l'ironie, le code-switching long, les formes rares. C'est le point d'amélioration prioritaire pour votre travail de modèles.

## Prétraitement (`nlp/preprocessing`)
`cleaner` (HTML, URL, mentions, emojis → `emojipos`/`emojineg`, caractères répétés) → `language_detection` → `text_normalizer` : arabizi (`5→kh, 7→h, 9→q, 8→gh`, lettres répétées réduites), arabe/darija (harakat, tatweel, variantes d'alef/ya/ta marbuta), latin (minuscule, sans accents). Le texte original n'est jamais modifié (colonne `original_text`).

## Ajouter un modèle entraîné
Convention : `backend/app/nlp/weights/<tâche>/` ; `metadata.json` = `{"name","version","trained_at","metrics":{...}}`.
| Tâche | Fichier(s) attendu(s) | Interface |
|---|---|---|
| `sentiment` | `model.joblib` : pipeline scikit-learn avec `predict_proba` et `classes_ ⊂ {positive, negative, neutral}` **ou** dossier Hugging Face (`config.json`, poids, tokenizer ; nécessite `torch` + `transformers`) avec `label_map` dans `metadata.json` si les labels diffèrent | `SklearnSentiment` / `HFSentiment` |
| `language_detection` | `model.joblib` (pipeline texte → classes `darija, arabizi, arabic, french, english`) | `TrainedLanguageDetector` |
| `absa` | `aspect_model.joblib` : pipeline multi-label, `classes_` = noms d'aspects, `predict_proba` | `TrainedAspectClassifier` (complète le lexique) |
| `topic_modeling` | rien : ajusté sur les données de chaque entreprise | — |

Étapes : (1) déposez les fichiers ; (2) *Admin → Modèles → Recharger les poids* (ou redémarrez) ; (3) vérifiez le statut `trained` et la version dans *Admin → Modèles* et *Analyse NLP* ; (4) relancez l'analyse avec « ré-analyser » (`POST /analysis/run {"reanalyze": true}`) pour recalculer l'existant. Chaque analyse enregistre la version de modèle utilisée.
Si les poids sont illisibles : repli **visible** sur la baseline (erreur affichée dans le monitoring), l'application reste utilisable.
Pour un autre type de modèle : créez une classe avec `predict(text) -> SentimentPrediction` dans `sentiment/model.py` et branchez-la dans `model_loader/loader.py` (un seul endroit).

## Entraîner / évaluer
```bash
cd backend
python -m app.scripts.train_sentiment --csv ../data/raw/annotated.csv --text-col text --label-col label
```
Entraîne TF-IDF caractères + régression logistique avec le **même prétraitement qu'en production**, évalue sur 20 % tenus à l'écart (Accuracy, Precision/Recall/Macro-F1) et installe le modèle. Évaluer n'importe quel prédicteur : `sentiment/evaluator.py::evaluate_csv`. ABSA : `aspect_based_sentiment/evaluator.py::evaluate_pairs` (P/R/F1 sur les paires aspect-sentiment).
**Ne présentez pas** les métriques du script comme celles d'un modèle final : elles dépendent de votre jeu annoté.
