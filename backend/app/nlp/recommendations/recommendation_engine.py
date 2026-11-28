"""Recommandations dérivées uniquement des statistiques réelles (aucune donnée inventée)."""

ACTIONS = {
    "Prix": "Revoir la politique tarifaire ou mieux communiquer la valeur (promotions ciblées, comparaison avec la concurrence).",
    "Qualité": "Auditer les lots/produits cités dans les retours négatifs et renforcer le contrôle qualité.",
    "Livraison": "Examiner les délais et le partenaire logistique ; informer proactivement les clients des retards.",
    "Service client": "Former l'équipe, réduire les temps de réponse et analyser les réclamations récurrentes.",
    "Expérience utilisateur": "Corriger les points de friction du site/de l'application (paiement, commande, bugs).",
    "Disponibilité": "Réviser la gestion des stocks et afficher la disponibilité en temps réel.",
    "Emballage": "Renforcer la protection et la qualité de l'emballage pour limiter la casse.",
}
STRENGTH = "Identifier les facteurs de satisfaction et les valoriser dans la communication et la formation."


def _ratio(s: dict, key: str) -> float:
    t = s.get("pos", 0) + s.get("neg", 0) + s.get("neu", 0)
    return s.get(key, 0) / t if t else 0.0


def _total(s: dict) -> int:
    return s.get("pos", 0) + s.get("neg", 0) + s.get("neu", 0)


def build_recommendations(recent: dict, previous: dict | None = None, min_mentions: int = 5,
                          neg_threshold: float = 0.4, delta_threshold: float = 0.15) -> list[dict]:
    """recent/previous : {aspect: {"pos":int,"neg":int,"neu":int}}. Retourne des recommandations justifiées par des chiffres."""
    previous = previous or {}
    recs = []
    for aspect, s in recent.items():
        n = _total(s)
        if n < min_mentions:
            continue
        neg, pos = _ratio(s, "neg"), _ratio(s, "pos")
        prev = previous.get(aspect)
        prev_neg = _ratio(prev, "neg") if prev and _total(prev) >= min_mentions else None
        delta = (neg - prev_neg) if prev_neg is not None else None
        evidence = {"mentions": n, "negative_ratio": round(neg, 3), "positive_ratio": round(pos, 3),
                    "previous_negative_ratio": round(prev_neg, 3) if prev_neg is not None else None,
                    "delta_negative": round(delta, 3) if delta is not None else None}
        if delta is not None and delta >= delta_threshold and neg >= 0.25:
            recs.append({"aspect": aspect, "kind": "alert", "priority": "high",
                         "problem": f"Les retours négatifs sur « {aspect} » augmentent ({prev_neg:.0%} → {neg:.0%}).",
                         "evidence": evidence, "action": ACTIONS.get(aspect, "Analyser les causes des retours négatifs sur cet aspect.")})
        elif neg >= neg_threshold:
            prio = "high" if neg >= 0.6 else "medium"
            recs.append({"aspect": aspect, "kind": "risk", "priority": prio,
                         "problem": f"« {aspect} » est négatif dans {neg:.0%} des {n} mentions.",
                         "evidence": evidence, "action": ACTIONS.get(aspect, "Analyser les causes des retours négatifs sur cet aspect.")})
        elif pos >= 0.6:
            recs.append({"aspect": aspect, "kind": "strength", "priority": "low",
                         "problem": f"« {aspect} » est positif dans {pos:.0%} des {n} mentions.",
                         "evidence": evidence, "action": STRENGTH})
    order = {"high": 0, "medium": 1, "low": 2}
    return sorted(recs, key=lambda r: (order[r["priority"]], -r["evidence"]["mentions"]))
