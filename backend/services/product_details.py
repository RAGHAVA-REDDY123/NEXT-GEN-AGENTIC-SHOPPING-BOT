import re

from sqlalchemy import func, or_, select

from backend.models.product import Product, ProductReview
from backend.services.embeddings import embed_text
from backend.services.product_search import run_product_search, serialize_product


def find_product(db, identifier):
    clean_id = re.sub(r"^pid\s*:\s*", "", str(identifier).strip(), flags=re.IGNORECASE).strip()
    if not clean_id:
        return None
    if clean_id.isdigit():
        return db.scalars(select(Product).where(Product.id == int(clean_id))).first()

    lowered = clean_id.lower()
    stmt = (
        select(Product)
        .where(
            or_(
                func.lower(Product.slug) == lowered,
                func.lower(Product.title).ilike(f"%{lowered}%"),
                func.lower(Product.slug).ilike(f"%{lowered}%"),
            )
        )
        .order_by(Product.rating.desc())
        .limit(1)
    )
    product = db.scalars(stmt).first()
    if product:
        return product

    words = []
    for word in clean_id.split():
        if len(word) > 1:
            words.append(word.lower())

    if words:
        conditions = []
        for word in words:
            conditions.append(func.lower(Product.title).ilike(f"%{word}%"))
        matched = db.scalars(select(Product).where(*conditions).order_by(Product.rating.desc()).limit(1)).first()
        if matched:
            return matched

    # Reuse the main hybrid + trigram + CrossEncoder search for typos or partial phrasing.
    search_result = run_product_search(db, query=clean_id, limit=1)
    if search_result.get("status") == "ok" and search_result.get("products"):
        top_id = search_result["products"][0]["id"]
        return db.scalars(select(Product).where(Product.id == int(top_id))).first()
    return None


def _fetch_reviews(db, product_id, topic, limit=3):
    base_stmt = select(ProductReview).where(ProductReview.product_id == product_id)
    clean_topic = topic.strip().lower()

    if clean_topic in ("best", "positive", "top"):
        stmt = (
            base_stmt.where(ProductReview.rating >= 4)
            .order_by(ProductReview.helpful_votes.desc(), ProductReview.rating.desc())
            .limit(limit)
        )
        return list(db.scalars(stmt).all())

    if clean_topic in ("worst", "critical", "negative", "complaints"):
        stmt = (
            base_stmt.where(ProductReview.rating <= 3)
            .order_by(ProductReview.helpful_votes.desc(), ProductReview.rating.asc())
            .limit(limit)
        )
        return list(db.scalars(stmt).all())

    if clean_topic != "summary":
        topic_vector = embed_text(topic.strip())
        stmt = (
            base_stmt.where(ProductReview.embedding.isnot(None))
            .order_by(ProductReview.embedding.cosine_distance(topic_vector))
            .limit(limit)
        )
        return list(db.scalars(stmt).all())

    positive_reviews = list(
        db.scalars(base_stmt.where(ProductReview.rating >= 4).order_by(ProductReview.helpful_votes.desc()).limit(2)).all()
    )
    critical_reviews = list(
        db.scalars(base_stmt.where(ProductReview.rating <= 3).order_by(ProductReview.helpful_votes.desc()).limit(1)).all()
    )
    return positive_reviews + critical_reviews


def get_product_details(db, identifier, review_topic=None):
    product = find_product(db, identifier)
    if not product:
        return None

    details = serialize_product(product)
    details["description"] = product.description
    details["tags"] = product.tags

    if review_topic:
        matched_reviews = _fetch_reviews(db, product.id, review_topic, limit=3)
        details["review_topic"] = review_topic
        review_list = []
        for review in matched_reviews:
            review_list.append(
                {
                    "review_id": review.id,
                    "rating": f"{review.rating}/5",
                    "title": review.title,
                    "comment": review.comment,
                    "author": review.author_name,
                }
            )
        details["customer_reviews"] = review_list
    return details
