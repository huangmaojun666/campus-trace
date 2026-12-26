"""BM25 over the caller's already authorised, verified document versions."""
from collections import Counter
from math import log1p
import re
import unicodedata

from .embeddings import chunks


def canonical(text):
    return unicodedata.normalize("NFKC", text).casefold()


def tokens(text):
    # Chinese unigrams give recall, overlapping bigrams preserve local word order.
    for span in re.findall(r"[\u3400-\u9fff]+|[^\W_\u3400-\u9fff]+", canonical(text)):
        if "\u3400" <= span[0] <= "\u9fff":
            yield from span
            yield from (span[i:i+2] for i in range(len(span)-1))
        else:
            yield span


def search(rows, question, history=(), k1=1.2, b=0.75):
    weights = dict.fromkeys(tokens(question), 1.0)
    for age, previous in enumerate(history[:2], 1):
        for term in tokens(previous):
            weights.setdefault(term, 0.25 ** age)
    if not weights:
        return []
    documents, df = [], Counter()
    total = 0
    for row in rows:
        for index, text in enumerate(chunks(row), 1):
            counts = Counter(tokens(row["title"] + "\n" + text))
            length = sum(counts.values())
            total += length
            tf = {term: counts[term] for term in counts.keys() & weights.keys()}
            df.update(tf.keys())
            documents.append((row, index, text, length, tf))
    if not total:
        return []
    n = len(documents)
    average = total / n
    idf = {term: log1p((n - freq + 0.5) / (freq + 0.5)) for term, freq in df.items()}
    hits = []
    for row, index, text, length, tf in documents:
        factor = k1 * (1 - b + b * length / average)
        score = sum(weights[t] * idf[t] * f * (k1 + 1) / (f + factor) for t, f in tf.items())
        if score > 0:
            hits.append(dict(doc_id=row["id"], v=row["v"], chunk=index, text=text,
                             score=round(score, 6)))
    return sorted(hits, key=lambda hit: -hit["score"])
