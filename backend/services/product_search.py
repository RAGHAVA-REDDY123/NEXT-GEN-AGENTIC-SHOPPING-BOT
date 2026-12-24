import math
import re

from sqlalchemy import String, cast, func, or_, select, text

from backend.models.product import Product
from backend.services.embeddings import cosine_sim, embed_text, embed_texts, rerank_scores
from backend.services.metrics import record_search_result

MIN_SEMANTIC_SIMILARITY = 0.52
CATEGORY_SIMILARITY_THRESHOLD = 0.65
_CATEGORY_EMBEDDINGS = None

_STOPWORDS = {
    "a", "about", "above", "all", "an", "and", "any", "are", "around", "as", "at",
    "be", "below", "best", "between", "but", "buy", "by", "can", "could", "daily",
    "do", "does", "find", "for", "from", "get", "give", "good", "great", "have",
    "help", "i", "in", "into", "is", "it", "its", "just", "like", "looking", "me",
    "more", "my", "need", "new", "nice", "of", "on", "one", "or", "other", "our",
    "please", "recommend", "search", "show", "some", "something", "suggest", "tell",
    "than", "that", "the", "their", "them", "these", "this", "those", "to", "top",
    "under", "use", "very", "want", "what", "which", "with", "work", "working", "would",
}

_KEYED_ATTRIBUTES = {
    "color", "material", "ram", "storage", "size", "fit", "occasion", "processor", "display",
}


def normalize_query(query):
    if not query:
        return ""
    cleaned = re.sub(
        r"\b(\d+(?:\.\d+)?)\s*k\b",
        lambda match: str(int(float(match.group(1)) * 1000)),
        query.strip().lower(),
    )
    cleaned = re.sub(r"[₹$?,!]+", " ", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def _meaningful_tokens(clean_query):
    if not clean_query:
        return []
    tokens = []
    for raw_word in clean_query.split():
        cleaned_word = re.sub(r"[^a-z0-9]", "", raw_word)
        if len(cleaned_word) >= 2 and cleaned_word not in _STOPWORDS:
            tokens.append(cleaned_word)
    return tokens


def _known_category_vectors(db):
    global _CATEGORY_EMBEDDINGS
    if _CATEGORY_EMBEDDINGS is None:
        rows = db.scalars(select(func.lower(Product.category)).distinct()).all()
        categories = set()
        for row in rows:
            if row:
                categories.add(row)
        sorted_categories = sorted(categories)

        display_names = []
        for cat in sorted_categories:
            display_names.append(cat.replace("_", " "))

        vectors = embed_texts(display_names)
        _CATEGORY_EMBEDDINGS = dict(zip(sorted_categories, vectors))
    return _CATEGORY_EMBEDDINGS


def _resolve_category_and_query(db, query, category):
    raw_query = query or ""
    cat = category.strip().lower().replace(" ", "_") if category else None
    if cat:
        category_vectors = _known_category_vectors(db)
        if category_vectors:
            direct_match = None
            for known_cat in category_vectors:
                if known_cat == cat or cat in known_cat or known_cat in cat:
                    direct_match = known_cat
                    break

            if direct_match:
                cat = direct_match
            else:
                query_vec = embed_text(cat.replace("_", " "))
                best_cat = None
                best_sim = -1.0
                for known_cat, cat_vec in category_vectors.items():
                    sim = cosine_sim(query_vec, cat_vec)
                    if sim > best_sim:
                        best_sim = sim
                        best_cat = known_cat

                if best_sim >= CATEGORY_SIMILARITY_THRESHOLD:
                    cat = best_cat
                else:
                    raw_query = f"{raw_query} {cat.replace('_', ' ')}".strip()
                    cat = None
    return normalize_query(raw_query), cat


def _apply_filters(stmt, hard_filters, soft_attrs=None):
    if hard_filters.get("category"):
        cat = hard_filters["category"]
        stmt = stmt.where(or_(func.lower(Product.category) == cat, func.lower(Product.category).ilike(f"%{cat}%")))
    if hard_filters.get("brand"):
        brand = hard_filters["brand"].strip().lower()
        stmt = stmt.where(or_(func.lower(Product.brand) == brand, func.similarity(Product.brand, brand) >= 0.4))
    if hard_filters.get("min_price") is not None:
        stmt = stmt.where(Product.price >= hard_filters["min_price"])
    if hard_filters.get("max_price") is not None:
        stmt = stmt.where(Product.price <= hard_filters["max_price"])
    if hard_filters.get("min_rating") is not None:
        stmt = stmt.where(Product.rating >= hard_filters["min_rating"])
    if hard_filters.get("in_stock_only"):
        stmt = stmt.where(Product.stock_status != "out_of_stock")

    if soft_attrs:
        for key, val in soft_attrs.items():
            if not (key and val):
                continue
            attr_key = key.strip().lower()
            attr_val = val.strip().lower()
            if attr_key in _KEYED_ATTRIBUTES:
                attr_col = Product.attributes[attr_key].astext
                compact_val = attr_val.replace(" ", "")
                val_tokens = []
                for token in attr_val.split():
                    if len(token) >= 3:
                        val_tokens.append(token)

                match_clauses = [
                    func.lower(attr_col).ilike(f"%{attr_val}%"),
                    func.replace(func.lower(attr_col), " ", "").ilike(f"%{compact_val}%"),
                    (attr_col.is_(None))
                    & or_(
                        func.lower(Product.title).ilike(f"%{attr_val}%"),
                        func.lower(Product.description).ilike(f"%{attr_val}%"),
                    ),
                ]
                if attr_key == "color" and len(val_tokens) >= 2:
                    token_clauses = []
                    for token in val_tokens:
                        token_clauses.append(func.lower(attr_col).ilike(f"%{token}%"))
                    match_clauses.append(func.lower(Product.title).ilike(f"%{attr_val}%") & or_(*token_clauses))
                stmt = stmt.where(or_(*match_clauses))
            else:
                stmt = stmt.where(
                    or_(
                        func.lower(cast(Product.attributes, String)).ilike(f"%{attr_val}%"),
                        func.lower(Product.title).ilike(f"%{attr_val}%"),
                        func.lower(Product.description).ilike(f"%{attr_val}%"),
                    )
                )
    return stmt


def _keyword_search(db, clean_query, hard_filters, soft_attrs, pool_limit):
    if not clean_query:
        stmt = _apply_filters(select(Product), hard_filters, soft_attrs)
        return list(db.scalars(stmt.order_by(Product.rating.desc(), Product.review_count.desc()).limit(pool_limit)).all())

    tokens = _meaningful_tokens(clean_query)
    fts_input = " ".join(tokens) if tokens else clean_query

    ts_query = func.websearch_to_tsquery("english", fts_input)
    fts_stmt = _apply_filters(select(Product).where(Product.search_vector.op("@@")(ts_query)), hard_filters, soft_attrs)
    hits = list(db.scalars(fts_stmt.order_by(func.ts_rank(Product.search_vector, ts_query).desc()).limit(pool_limit)).all())

    seen_ids = set()
    for product in hits:
        seen_ids.add(product.id)

    if len(hits) < 6 and len(tokens) >= 2:
        or_expr = " | ".join(tokens[:6])
        or_ts = func.to_tsquery("english", or_expr)
        or_stmt = _apply_filters(select(Product).where(Product.search_vector.op("@@")(or_ts)), hard_filters, soft_attrs)
        or_rows = db.scalars(or_stmt.order_by(func.ts_rank(Product.search_vector, or_ts).desc()).limit(pool_limit)).all()
        for product in or_rows:
            if product.id not in seen_ids:
                hits.append(product)
                seen_ids.add(product.id)

    if len(hits) < 6:
        if tokens:
            words = tokens[:5]
        else:
            words = []
            for word in clean_query.split():
                if len(word) >= 2:
                    words.append(word)
            words = words[:5]

        trgm_stmt = _apply_filters(select(Product), hard_filters, soft_attrs)
        if words:
            clauses = []
            for word in words:
                clauses.append(
                    or_(
                        func.lower(Product.title).ilike(f"%{word}%"),
                        func.lower(Product.brand).ilike(f"%{word}%"),
                        func.lower(Product.category).ilike(f"%{word}%"),
                        func.lower(cast(Product.attributes, String)).ilike(f"%{word}%"),
                        func.similarity(Product.brand, word) >= 0.4,
                    )
                )
            trgm_stmt = trgm_stmt.where(or_(*clauses))

        trgm_stmt = trgm_stmt.order_by(func.similarity(Product.title, clean_query).desc(), Product.rating.desc()).limit(pool_limit)
        for product in db.scalars(trgm_stmt).all():
            if product.id not in seen_ids:
                hits.append(product)
                seen_ids.add(product.id)
    return hits


def _vector_search(db, query_vector, hard_filters, soft_attrs, pool_limit):
    has_filters = bool(soft_attrs)
    if not has_filters:
        for val in hard_filters.values():
            if val is not None and val is not False:
                has_filters = True
                break

    dist_expr = Product.embedding.cosine_distance(query_vector)
    vec_stmt = _apply_filters(
        select(Product, (1.0 - dist_expr).label("similarity")).where(Product.embedding.isnot(None)),
        hard_filters,
        soft_attrs,
    ).order_by(dist_expr).limit(pool_limit)

    if has_filters:
        count_stmt = _apply_filters(select(func.count(Product.id)).where(Product.embedding.isnot(None)), hard_filters, soft_attrs)
        filtered_count = db.scalar(count_stmt) or 0
        if filtered_count == 0:
            return []
        if filtered_count <= 500:
            with db.begin_nested():
                db.execute(text("SET LOCAL enable_indexscan = off;"))
                rows = db.execute(vec_stmt).all()
                results = []
                for row in rows:
                    results.append((row[0], float(row[1] or 0.0)))
                return results

    try:
        with db.begin_nested():
            db.execute(text("SET LOCAL hnsw.iterative_scan = relaxed_order;"))
            rows = db.execute(vec_stmt).all()
    except Exception:
        rows = db.execute(vec_stmt).all()

    results = []
    for row in rows:
        results.append((row[0], float(row[1] or 0.0)))
    return results


def _hybrid_retrieve(db, clean_query, query_vector, hard_filters, soft_attrs, pool_limit, rrf_k=60):
    keyword_hits = _keyword_search(db, clean_query, hard_filters, soft_attrs, pool_limit)
    if not query_vector:
        default_sim = 1.0 if clean_query else 0.8
        results = []
        for rank, product in enumerate(keyword_hits):
            results.append((product, 1.0 / (rank + 1), default_sim))
        return results

    vector_hits = _vector_search(db, query_vector, hard_filters, soft_attrs, pool_limit)
    rrf_scores = {}
    sim_scores = {}
    products_by_id = {}

    for rank, (product, sim) in enumerate(vector_hits, start=1):
        products_by_id[product.id] = product
        rrf_scores[product.id] = rrf_scores.get(product.id, 0.0) + (1.0 / (rrf_k + rank))
        sim_scores[product.id] = max(sim_scores.get(product.id, 0.0), sim)

    for rank, product in enumerate(keyword_hits, start=1):
        products_by_id[product.id] = product
        rrf_scores[product.id] = rrf_scores.get(product.id, 0.0) + (1.3 / (rrf_k + rank))
        if product.id not in sim_scores:
            if product.embedding is not None:
                sim_scores[product.id] = max(0.0, cosine_sim(query_vector, list(product.embedding)))
            else:
                sim_scores[product.id] = 0.45

    merged = []
    for pid, rrf_score in rrf_scores.items():
        merged.append((products_by_id[pid], rrf_score, sim_scores.get(pid, 0.0)))
    merged.sort(key=lambda item: item[1], reverse=True)
    return merged


def _build_rerank_doc(product):
    attr_parts = []
    if isinstance(product.attributes, dict):
        for key, value in product.attributes.items():
            attr_parts.append(f"{key}: {value}")
    attrs_text = "; ".join(attr_parts)

    tag_text = ""
    if isinstance(product.tags, list) and product.tags:
        tag_items = []
        for tag in product.tags:
            tag_items.append(str(tag))
        tag_text = ", ".join(tag_items)

    raw_parts = [
        product.title,
        product.brand,
        product.category.replace("_", " "),
        tag_text,
        product.description or "",
        attrs_text,
    ]
    non_empty = []
    for part in raw_parts:
        if part:
            non_empty.append(part)
    return " | ".join(non_empty)[:450]


def _rerank_candidates(candidates, query_text="", max_price=None, budget_relaxed=False):
    if not candidates:
        return []

    top_pool = candidates[:25]
    max_rrf = 0.0
    for _, rrf_val, _ in top_pool:
        if rrf_val > max_rrf:
            max_rrf = rrf_val

    ce_logits = None
    min_logit = 0.0
    logit_span = 0.0
    if query_text:
        docs = []
        for product, _, _ in top_pool:
            docs.append(_build_rerank_doc(product))
        ce_logits = rerank_scores(query_text, docs)
        if ce_logits:
            min_logit = min(ce_logits)
            logit_span = max(ce_logits) - min_logit

    scored_items = []
    for idx, (product, rrf_score, sim) in enumerate(top_pool):
        score = 0.0
        reasons = []
        rrf_norm = (rrf_score / max_rrf) if max_rrf > 0.0 else 0.0
        raw_logit = ce_logits[idx] if ce_logits is not None else None
        ce_prob = None
        if raw_logit is not None:
            clamped = max(min(raw_logit, 30.0), -30.0)
            ce_prob = 1.0 / (1.0 + math.exp(-clamped))

        if raw_logit is not None:
            ce_rel = ((raw_logit - min_logit) / logit_span) if logit_span > 1e-4 else (ce_prob or 0.0)
            rel_pts = (ce_rel * 35.0) + (rrf_norm * 20.0)
            score += rel_pts
            reasons.append(f"CrossEnc+RRF (+{rel_pts:.1f})")
        elif rrf_norm > 0.0:
            rel_pts = rrf_norm * 55.0
            score += rel_pts
            reasons.append(f"Relevance (+{rel_pts:.1f})")

        rating_pts = (float(product.rating) / 5.0) * 20.0
        score += rating_pts
        reasons.append(f"Rating {float(product.rating):.1f}/5 (+{rating_pts:.1f})")

        if product.review_count > 0:
            cred_pts = min(math.log10(product.review_count + 1) / 3.0, 1.0) * 10.0
            score += cred_pts
            reasons.append(f"{product.review_count} reviews (+{cred_pts:.1f})")

        if max_price and max_price > 0:
            price_val = float(product.price)
            budget_val = float(max_price)
            if price_val <= budget_val:
                score += 10.0
                reasons.append("Within budget (+10.0)")
            else:
                penalty_cap = 25.0 if budget_relaxed else 15.0
                penalty = min(((price_val - budget_val) / budget_val) * penalty_cap, penalty_cap)
                score -= penalty
                reasons.append(f"Over budget (-{penalty:.1f})")

        if product.stock_status == "in_stock":
            score += 5.0
            reasons.append("In stock (+5.0)")
        elif product.stock_status == "low_stock":
            score -= 2.0
            reasons.append("Low stock (-2.0)")
        elif product.stock_status == "out_of_stock":
            score -= 10.0
            reasons.append("Out of stock (-10.0)")

        rounded_ce = round(ce_prob, 3) if ce_prob is not None else None
        scored_items.append((product, round(score, 2), round(sim, 3), rounded_ce, "; ".join(reasons)))

    scored_items.sort(key=lambda item: item[1], reverse=True)
    return scored_items


def _find_sibling_variants(db, products, limit=4):
    seen_ids = []
    models = []
    for product in products:
        seen_ids.append(product.id)

    for product in products[:4]:
        attrs = product.attributes or {}
        model_name = attrs.get("model")
        if model_name and model_name not in models:
            models.append(str(model_name))
    if not models:
        return []

    stmt = (
        select(Product)
        .where(
            Product.stock_status != "out_of_stock",
            Product.attributes["model"].astext.in_(models),
            ~Product.id.in_(seen_ids),
        )
        .order_by(Product.rating.desc(), Product.price.asc())
        .limit(limit)
    )
    variants = list(db.scalars(stmt).all())
    serialized = []
    for variant in variants:
        serialized.append(serialize_product(variant))
    return serialized


def serialize_product(product, rank=None, score=None, sim=None):
    item = {
        "id": product.id,
        "sku": product.sku,
        "title": product.title,
        "slug": product.slug,
        "brand": product.brand,
        "category": product.category,
        "price": float(product.price),
        "stock_status": product.stock_status,
        "in_stock": product.stock_status != "out_of_stock",
        "rating": float(product.rating),
        "review_count": product.review_count,
        "attributes": product.attributes,
        "image_url": product.image_url,
    }
    if rank is not None:
        item["rank"] = rank
    if score is not None:
        item["ranking_score"] = score
    if sim is not None:
        item["similarity"] = sim
    return item


def run_product_search(
    db,
    query=None,
    category=None,
    brand=None,
    min_price=None,
    max_price=None,
    min_rating=None,
    in_stock_only=False,
    attributes=None,
    limit=8,
):
    clean_query, effective_cat = _resolve_category_and_query(db, query, category)
    query_vector = embed_text(clean_query) if clean_query else None

    clean_attrs = {}
    if attributes:
        for key, val in attributes.items():
            if key and val and str(val).strip():
                clean_attrs[key] = str(val).strip()

    hard_filters = {
        "category": effective_cat,
        "brand": brand,
        "min_price": min_price,
        "max_price": max_price,
        "min_rating": min_rating,
        "in_stock_only": in_stock_only,
    }
    pool_limit = max(limit * 4, 30)

    candidates = _hybrid_retrieve(db, clean_query, query_vector, hard_filters, clean_attrs or None, pool_limit)
    match_type = "exact"
    attribute_fallback = False
    budget_relaxed = False
    relaxed_constraints = []
    fallback_note = None

    def run_relaxed(relaxed_query_text, relaxed_hard, relaxed_soft):
        norm_query = normalize_query(relaxed_query_text)
        relaxed_vec = embed_text(norm_query) if norm_query else query_vector
        found = _hybrid_retrieve(db, norm_query, relaxed_vec, relaxed_hard, relaxed_soft, pool_limit)
        return found, norm_query

    if not candidates and len(clean_attrs) >= 2:
        drop_priority = ["color", "fit", "occasion", "display", "processor", "size", "material", "storage", "ram", "extra_spec"]
        ordered_keys = sorted(
            clean_attrs.keys(),
            key=lambda attr_name: drop_priority.index(attr_name.lower()) if attr_name.lower() in drop_priority else 99,
        )
        for drop_key in ordered_keys:
            kept_attrs = {}
            for k, v in clean_attrs.items():
                if k != drop_key:
                    kept_attrs[k] = v

            dropped_val = clean_attrs[drop_key]
            found, norm_q = run_relaxed(f"{query or ''} {dropped_val}".strip(), hard_filters, kept_attrs)
            if found:
                candidates = found
                clean_query = norm_q
                match_type = "partial_attribute_fallback"
                attribute_fallback = True
                relaxed_constraints = [f"{drop_key}={dropped_val}"]
                kept_parts = []
                for k, v in kept_attrs.items():
                    kept_parts.append(f"{k}={v}")
                fallback_note = (
                    f"Exact {drop_key} '{dropped_val}' was unavailable with the other specs; "
                    f"showing closest matches matching {', '.join(kept_parts)}."
                )
                break

    if not candidates and clean_attrs:
        soft_terms = " ".join(clean_attrs.values())
        found, norm_q = run_relaxed(f"{query or ''} {soft_terms}".strip(), hard_filters, None)
        if found:
            candidates = found
            clean_query = norm_q
            match_type = "attribute_fallback"
            attribute_fallback = True
            for k, v in clean_attrs.items():
                relaxed_constraints.append(f"{k}={v}")
            fallback_note = (
                f"Requested attribute(s) ({', '.join(relaxed_constraints)}) unavailable; "
                "showing closest matching alternatives."
            )

    if not candidates and (in_stock_only or max_price is not None or min_price is not None or (brand and effective_cat)):
        soft_terms = " ".join(clean_attrs.values())
        combined_text = f"{query or ''} {soft_terms}".strip()

        if in_stock_only:
            relaxed_hard = dict(hard_filters)
            relaxed_hard["in_stock_only"] = False
            found, norm_q = run_relaxed(combined_text, relaxed_hard, clean_attrs or None)
            if not found and clean_attrs:
                found, norm_q = run_relaxed(combined_text, relaxed_hard, None)
                for k, v in clean_attrs.items():
                    relaxed_constraints.append(f"{k}={v}")
            if found:
                candidates = found
                clean_query = norm_q
                match_type = "stock_relaxed"
                attribute_fallback = bool(clean_attrs)
                relaxed_constraints.append("in_stock_only=true")
                fallback_note = "Exact matching item(s) are currently out of stock; showing matching entries and available in-stock variants."

        if not candidates and (max_price is not None or min_price is not None):
            relaxed_hard = dict(hard_filters)
            relaxed_hard["min_price"] = None
            relaxed_hard["max_price"] = None
            relaxed_hard["in_stock_only"] = False
            found, norm_q = run_relaxed(combined_text, relaxed_hard, None)
            if found:
                candidates = found
                clean_query = norm_q
                match_type = "budget_relaxed"
                budget_relaxed = True
                if max_price is not None:
                    relaxed_constraints.append(f"max_price={max_price}")
                if min_price is not None:
                    relaxed_constraints.append(f"min_price={min_price}")
                fallback_note = "No items matched inside the exact budget window; showing closest alternatives nearest to your budget."

        if not candidates and brand and effective_cat:
            relaxed_hard = dict(hard_filters)
            relaxed_hard["brand"] = None
            relaxed_hard["min_price"] = None
            relaxed_hard["max_price"] = None
            relaxed_hard["in_stock_only"] = False
            found, norm_q = run_relaxed(combined_text, relaxed_hard, None)
            if found:
                candidates = found
                clean_query = norm_q
                match_type = "brand_unavailable_alternatives"
                relaxed_constraints.append(f"brand={brand}")
                cat_label = effective_cat.replace("_", " ")
                fallback_note = f"No '{brand}' items found in {cat_label}; showing closest {cat_label} alternatives instead."

    if not candidates and effective_cat:
        cat_only = {
            "category": effective_cat,
            "brand": None,
            "min_price": None,
            "max_price": None,
            "min_rating": None,
            "in_stock_only": False,
        }
        found, norm_q = run_relaxed("", cat_only, None)
        if found:
            candidates = found
            clean_query = norm_q
            match_type = "category_alternatives"
            relaxed_constraints.append("specific_query")
            cat_label = effective_cat.replace("_", " ")
            fallback_note = f"No exact match for every constraint; showing top-rated items from {cat_label}."

    if not candidates:
        return record_search_result(
            {
                "status": "no_matches",
                "match_type": "none",
                "top_similarity": 0.0,
                "close_match_count": 0,
                "attribute_fallback": False,
                "relaxed_attributes": [],
                "relaxed_constraints": [],
                "fallback_note": None,
                "products": [],
                "sibling_variants": [],
            }
        )

    reranked_all = _rerank_candidates(
        candidates,
        query_text=clean_query,
        max_price=max_price,
        budget_relaxed=budget_relaxed,
    )

    distinct_models = set()
    for row in reranked_all:
        product = row[0]
        attrs = product.attributes or {}
        distinct_models.add(attrs.get("model", product.title))

    if len(distinct_models) >= 3:
        ranked = []
        overflow = []
        per_model_count = {}
        for row in reranked_all:
            product = row[0]
            attrs = product.attributes or {}
            model_key = attrs.get("model", product.title)
            if per_model_count.get(model_key, 0) < 2 and len(ranked) < limit:
                ranked.append(row)
                per_model_count[model_key] = per_model_count.get(model_key, 0) + 1
            else:
                overflow.append(row)
        ranked = (ranked + overflow)[:limit]
    else:
        ranked = reranked_all[:limit]

    top_sim = 0.0
    top_ce = None
    for _, _, sim, ce_score, _ in ranked:
        if sim > top_sim:
            top_sim = sim
        if ce_score is not None and (top_ce is None or ce_score > top_ce):
            top_ce = ce_score

    if effective_cat is None and match_type == "exact" and clean_query and top_sim < MIN_SEMANTIC_SIMILARITY:
        meaningful = _meaningful_tokens(clean_query)
        query_roots = set()
        for token in meaningful:
            if len(token) >= 3:
                root = token[:-1] if (len(token) > 4 and token.endswith("s")) else token
                query_roots.add(root)

        top_text_parts = []
        for product, _, _, _, _ in ranked[:3]:
            tag_str = " ".join(product.tags or [])
            top_text_parts.append(
                f"{product.title} {product.brand} {product.category} {product.description or ''} {tag_str} {product.attributes}"
            )
        top_text = " ".join(top_text_parts).lower()

        token_hits = 0
        for root in query_roots:
            if root in top_text:
                token_hits += 1

        required_hits = 2 if len(query_roots) >= 3 else 1
        ce_weak = (top_ce is None) or (top_ce < 0.25)
        if query_roots and token_hits < required_hits and ce_weak:
            return record_search_result(
                {
                    "status": "out_of_catalogue",
                    "match_type": "out_of_catalogue",
                    "top_similarity": round(top_sim, 3),
                    "close_match_count": 0,
                    "attribute_fallback": False,
                    "relaxed_attributes": [],
                    "relaxed_constraints": [],
                    "fallback_note": None,
                    "products": [],
                    "sibling_variants": [],
                }
            )

    top_products = []
    serialized_items = []
    has_out_of_stock = False
    for rank_idx, (product, score_val, sim_val, _, _) in enumerate(ranked, start=1):
        top_products.append(product)
        if product.stock_status == "out_of_stock":
            has_out_of_stock = True
        serialized_items.append(serialize_product(product, rank=rank_idx, score=score_val, sim=sim_val))

    sibling_variants = []
    if has_out_of_stock or match_type in ("stock_relaxed", "attribute_fallback", "partial_attribute_fallback"):
        sibling_variants = _find_sibling_variants(db, top_products, limit=4)

    close_matches = 0
    if clean_query:
        query_words = []
        for word in _meaningful_tokens(clean_query):
            if len(word) >= 3:
                query_words.append(word)

        for item in serialized_items:
            haystack = f"{item['title']} {item['brand']} {item['category']} {item['attributes']}".lower()
            if query_words:
                matched_all = True
                for word in query_words:
                    if word not in haystack:
                        matched_all = False
                        break
                if matched_all:
                    close_matches += 1

    relaxed_attr_list = []
    for constraint in relaxed_constraints:
        if "=" in constraint:
            relaxed_attr_list.append(constraint)

    return record_search_result(
        {
            "status": "ok",
            "match_type": match_type,
            "top_similarity": round(top_sim, 3),
            "close_match_count": close_matches,
            "attribute_fallback": attribute_fallback,
            "relaxed_attributes": relaxed_attr_list,
            "relaxed_constraints": relaxed_constraints,
            "fallback_note": fallback_note,
            "products": serialized_items,
            "sibling_variants": sibling_variants,
        }
    )
