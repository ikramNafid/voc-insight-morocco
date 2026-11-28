"""Topic modeling : TF-IDF + NMF (ou KMeans en repli) ajusté sur les feedbacks de l'entreprise."""
from dataclasses import dataclass, field

import numpy as np
from sklearn.decomposition import NMF
from sklearn.feature_extraction.text import TfidfVectorizer

STOP = set("""ref réf le la les de des du un une et est en au aux pour par sur dans avec sans que qui quoi ce cette ces je tu il elle nous vous ils elles ne pas plus tres trop bien
c'est cest mais ou où a ai as ont été etait est sont suis the and is was are very for with this that not but you your my its from have has had had of to in it on at
ديال في من على هاد هادي و لي ما كان كاين واش بزاف دابا ب ل ا ال
wach dyal diyal fi men 3la had hadi w li ma kan kayn bzaf daba l d f""".split())


@dataclass
class TopicResult:
    topics: list[dict] = field(default_factory=list)  # label, keywords, size
    assignments: list[int] = field(default_factory=list)  # index de topic par document (-1 = aucun)


def extract_topics(docs: list[str], n_topics: int | None = None, top_words: int = 6, min_docs: int = 10) -> TopicResult:
    docs = [d for d in docs]
    valid = [i for i, d in enumerate(docs) if d and len(d.split()) >= 2]
    if len(valid) < min_docs:
        return TopicResult(topics=[], assignments=[-1] * len(docs))
    k = n_topics or max(2, min(8, len(valid) // 15 + 2))
    vec = TfidfVectorizer(stop_words=list(STOP), min_df=2, max_df=0.8, ngram_range=(1, 2), token_pattern=r"(?u)\b[\w']{3,}\b")
    try:
        X = vec.fit_transform([docs[i] for i in valid])
    except ValueError:
        return TopicResult(topics=[], assignments=[-1] * len(docs))
    if X.shape[1] < k:
        k = max(1, X.shape[1])
    nmf = NMF(n_components=k, random_state=42, init="nndsvda", max_iter=400)
    W = nmf.fit_transform(X)
    terms = np.array(vec.get_feature_names_out())
    assign = [-1] * len(docs)
    for row, i in enumerate(valid):
        if W[row].max() > 0:
            assign[i] = int(W[row].argmax())
    topics = []
    for t in range(k):
        words = terms[nmf.components_[t].argsort()[::-1][:top_words]].tolist()
        topics.append({"label": " / ".join(words[:3]), "keywords": words, "size": sum(1 for a in assign if a == t)})
    return TopicResult(topics=topics, assignments=assign)
