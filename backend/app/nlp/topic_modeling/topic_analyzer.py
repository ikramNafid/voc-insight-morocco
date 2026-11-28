"""Enrichit les topics avec le taux de feedbacks négatifs (identifier les principales préoccupations)."""


def enrich_topics(topics: list[dict], assignments: list[int], sentiments: list[str]) -> list[dict]:
    for t_idx, t in enumerate(topics):
        idxs = [i for i, a in enumerate(assignments) if a == t_idx]
        neg = sum(1 for i in idxs if sentiments[i] == "negative")
        t["negative_ratio"] = round(neg / len(idxs), 3) if idxs else 0.0
    return sorted(topics, key=lambda t: t["size"], reverse=True)
