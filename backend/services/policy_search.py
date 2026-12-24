from sqlalchemy import func, select

from backend.models.product import PolicySection
from backend.services.embeddings import embed_text
from backend.services.product_search import normalize_query


def search_policy(db, query, category=None, limit=3, rrf_k=60):
    clean_query = normalize_query(query) or (query or "").strip()
    query_vector = embed_text(clean_query) if clean_query else None

    base_stmt = select(PolicySection)
    if category:
        base_stmt = base_stmt.where(func.lower(PolicySection.category) == category.strip().lower())

    lexical_rows = []
    if clean_query:
        ts_query = func.websearch_to_tsquery("english", clean_query)
        fts_stmt = base_stmt.where(PolicySection.search_vector.op("@@")(ts_query)).order_by(
            func.ts_rank(PolicySection.search_vector, ts_query).desc()
        )
        lexical_rows = list(db.scalars(fts_stmt.limit(limit * 2)).all())

    vector_rows = []
    if query_vector:
        vec_stmt = select(PolicySection).where(PolicySection.embedding.isnot(None))
        if category:
            vec_stmt = vec_stmt.where(func.lower(PolicySection.category) == category.strip().lower())
        vec_stmt = vec_stmt.order_by(PolicySection.embedding.cosine_distance(query_vector)).limit(limit * 2)
        vector_rows = list(db.scalars(vec_stmt).all())

    if not lexical_rows and not vector_rows:
        selected_rows = list(db.scalars(base_stmt.limit(limit)).all())
    else:
        scores = {}
        sections_by_id = {}

        for rank, section in enumerate(lexical_rows, start=1):
            sections_by_id[section.id] = section
            scores[section.id] = scores.get(section.id, 0.0) + (1.2 / (rrf_k + rank))

        for rank, section in enumerate(vector_rows, start=1):
            sections_by_id[section.id] = section
            scores[section.id] = scores.get(section.id, 0.0) + (1.0 / (rrf_k + rank))

        ranked_ids = sorted(scores.items(), key=lambda item: item[1], reverse=True)
        selected_rows = []
        for section_id, _ in ranked_ids[:limit]:
            selected_rows.append(sections_by_id[section_id])

    results = []
    for section in selected_rows:
        results.append(
            {
                "section_code": section.section_code,
                "category": section.category,
                "title": section.title,
                "content": section.content,
            }
        )
    return results
