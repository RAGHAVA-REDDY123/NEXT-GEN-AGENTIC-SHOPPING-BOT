_EMBEDDING_MODEL = None
_RERANKER_MODEL = None
_RERANKER_FAILED = False


def get_embedding_model():
    global _EMBEDDING_MODEL
    if _EMBEDDING_MODEL is None:
        from sentence_transformers import SentenceTransformer

        try:
            _EMBEDDING_MODEL = SentenceTransformer("all-MiniLM-L6-v2", local_files_only=True)
        except Exception:
            _EMBEDDING_MODEL = SentenceTransformer("all-MiniLM-L6-v2")
    return _EMBEDDING_MODEL


def get_reranker():
    global _RERANKER_MODEL, _RERANKER_FAILED
    if _RERANKER_MODEL is None and not _RERANKER_FAILED:
        try:
            from sentence_transformers import CrossEncoder

            try:
                _RERANKER_MODEL = CrossEncoder("cross-encoder/ms-marco-MiniLM-L-6-v2", local_files_only=True)
            except Exception:
                _RERANKER_MODEL = CrossEncoder("cross-encoder/ms-marco-MiniLM-L-6-v2")
        except Exception:
            _RERANKER_FAILED = True
            return None
    return _RERANKER_MODEL


def rerank_scores(query, documents):
    if not query or not documents:
        return None
    reranker = get_reranker()
    if reranker is None:
        return None

    pairs = []
    for document in documents:
        pairs.append((query, document))

    raw_scores = reranker.predict(pairs)
    scores = []
    for value in raw_scores:
        scores.append(float(value))
    return scores


def embed_text(text):
    if not text or not text.strip():
        return [0.0] * 384
    return get_embedding_model().encode(text.strip(), normalize_embeddings=True).tolist()


def embed_texts(texts):
    if not texts:
        return []
    return get_embedding_model().encode(texts, normalize_embeddings=True, show_progress_bar=False).tolist()


def cosine_sim(vector_a, vector_b):
    total = 0.0
    for a, b in zip(vector_a, vector_b):
        total += a * b
    return total


def build_product_embedding_text(product):
    
    attributes = product.get("attributes", {})
    attr_parts = []
    if isinstance(attributes, dict):
        for key, value in attributes.items():
            attr_parts.append(f"{key}: {value}")
    attr_text = "; ".join(attr_parts)

    raw_tags = product.get("tags", [])
    tag_text = ""
    if isinstance(raw_tags, list) and raw_tags:
        tag_items = []
        for tag in raw_tags:
            tag_items.append(str(tag))
        tag_text = ", ".join(tag_items)

    reviews = product.get("reviews", [])
    review_highlights = ""
    if isinstance(reviews, list) and reviews:
        sorted_reviews = sorted(
            reviews,
            key=lambda rev: (
                int(rev.get("votes", rev.get("helpful_votes", 0)) or 0),
                int(rev.get("rating", 0) or 0),
            ),
            reverse=True,
        )
        snippets = []
        for review in sorted_reviews[:3]:
            rev_title = str(review.get("title", "")).strip()
            rev_comment = str(review.get("comment", "")).strip()[:140]
            if rev_title or rev_comment:
                snippets.append(f"{rev_title} - {rev_comment}".strip(" -"))
        if snippets:
            review_highlights = "Buyer feedback: " + "; ".join(snippets)

    raw_parts = [
        product.get("title", ""),
        product.get("brand", ""),
        product.get("category", ""),
        tag_text,
        product.get("description", ""),
        attr_text,
        review_highlights,
    ]
    non_empty_parts = []
    for part in raw_parts:
        if part:
            non_empty_parts.append(part)
    return " | ".join(non_empty_parts)
