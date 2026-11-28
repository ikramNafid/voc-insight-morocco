"""Évaluation ABSA au niveau (aspect, sentiment) : Precision / Recall / F1 micro sur les paires, + accuracy du sentiment sur aspects trouvés."""


def evaluate_pairs(gold: list[set[tuple[str, str]]], pred: list[set[tuple[str, str]]]) -> dict:
    tp = fp = fn = 0
    asp_tp = asp_fp = asp_fn = 0
    sent_ok = sent_total = 0
    for g, p in zip(gold, pred):
        tp += len(g & p)
        fp += len(p - g)
        fn += len(g - p)
        ga, pa = {a for a, _ in g}, {a for a, _ in p}
        asp_tp += len(ga & pa)
        asp_fp += len(pa - ga)
        asp_fn += len(ga - pa)
        gd = dict(g)
        for a, s in p:
            if a in gd:
                sent_total += 1
                sent_ok += int(gd[a] == s)

    def prf(tp, fp, fn):
        pr = tp / (tp + fp) if tp + fp else 0.0
        rc = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * pr * rc / (pr + rc) if pr + rc else 0.0
        return round(pr, 4), round(rc, 4), round(f1, 4)

    p, r, f = prf(tp, fp, fn)
    ap, ar, af = prf(asp_tp, asp_fp, asp_fn)
    return {"pair_precision": p, "pair_recall": r, "pair_f1": f, "aspect_precision": ap, "aspect_recall": ar, "aspect_f1": af,
            "sentiment_accuracy_on_matched": round(sent_ok / sent_total, 4) if sent_total else None, "n": len(gold)}
