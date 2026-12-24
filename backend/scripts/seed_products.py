import gc
import json
import os
import re
import sys
from decimal import Decimal
from pathlib import Path

os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

from sqlalchemy import text

project_root = Path(__file__).resolve().parents[2]
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from backend.database.connection import Base, engine, get_db_session
from backend.models.product import PolicySection, Product, ProductReview
from backend.services.embeddings import build_product_embedding_text, get_embedding_model

CATALOGUE_FILE = project_root / "backend" / "data" / "catalogue.json"
POLICY_FILE = project_root / "backend" / "data" / "store_policy.txt"

_POLICY_CATEGORY_MAP = {
    "RET": "returns",
    "SHIP": "shipping",
    "WAR": "warranty",
}


def _slugify(value):
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")


def _parse_policy_sections():
    text_body = POLICY_FILE.read_text(encoding="utf-8")
    sections = []
    current = None

    for raw_line in text_body.splitlines():
        line = raw_line.strip()
        match = re.match(r"^\[POLICY:([A-Z]+-\d+)\]\s+(.+)$", line)
        if match:
            if current:
                current["content"] = "\n".join(current["lines"]).strip()
                del current["lines"]
                sections.append(current)
            code = match.group(1)
            prefix = code.split("-")[0]
            current = {
                "section_code": code,
                "category": _POLICY_CATEGORY_MAP.get(prefix, "general"),
                "title": match.group(2).strip(),
                "lines": [],
            }
        elif current and line:
            current["lines"].append(line)

    if current:
        current["content"] = "\n".join(current["lines"]).strip()
        del current["lines"]
        sections.append(current)
    return sections


def seed_database(batch_size=50):
    if not CATALOGUE_FILE.exists():
        raise FileNotFoundError(f"Catalogue file missing: {CATALOGUE_FILE}")

    catalogue = json.loads(CATALOGUE_FILE.read_text(encoding="utf-8"))
    policy_sections = _parse_policy_sections()

    print("Resetting PostgreSQL schema...")
    with engine.begin() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector;"))
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm;"))
        conn.execute(
            text(
                "DROP TABLE IF EXISTS cart_items, carts, order_items, orders, "
                "customer_addresses, inventories, product_reviews, products, policy_sections CASCADE;"
            )
        )
    Base.metadata.create_all(bind=engine)

    model = get_embedding_model()
    total_products = len(catalogue)
    print(f"Encoding & seeding {total_products} products and {len(policy_sections)} policy sections in chunks of {batch_size}...")

    policy_texts = []
    for sec in policy_sections:
        policy_texts.append(f"{sec['title']} | {sec['category']} | {sec['content']}")

    policy_vectors = model.encode(
        policy_texts, batch_size=16, normalize_embeddings=True, show_progress_bar=False
    ).tolist()

    total_reviews = 0

    with get_db_session() as db:
        policy_objects = []
        for idx, sec in enumerate(policy_sections):
            policy_objects.append(
                PolicySection(
                    section_code=sec["section_code"],
                    category=sec["category"],
                    title=sec["title"],
                    content=sec["content"],
                    embedding=policy_vectors[idx],
                )
            )
        db.add_all(policy_objects)
        db.flush()
        db.expunge_all()

        for start in range(0, total_products, batch_size):
            chunk = catalogue[start : start + batch_size]

            chunk_product_texts = []
            chunk_review_texts = []
            for item in chunk:
                chunk_product_texts.append(build_product_embedding_text(item))
                for review in item.get("reviews", []):
                    chunk_review_texts.append(f"{item['title']} | {review['title']} | {review['comment']}")

            chunk_product_vectors = model.encode(
                chunk_product_texts, batch_size=16, normalize_embeddings=True, show_progress_bar=False
            ).tolist()

            if chunk_review_texts:
                chunk_review_vectors = model.encode(
                    chunk_review_texts, batch_size=16, normalize_embeddings=True, show_progress_bar=False
                ).tolist()
            else:
                chunk_review_vectors = []

            product_objects = []
            for offset, item in enumerate(chunk):
                reviews = item.get("reviews", [])
                product = Product(
                    sku=item["sku"],
                    title=item["title"],
                    slug=f"{_slugify(item['title'])}-{item['sku'].lower()}",
                    description=item.get("description"),
                    attributes=item.get("attributes", {}),
                    tags=item.get("tags", []),
                    price=Decimal(str(item["price"])),
                    stock_status=item.get("stock_status", "in_stock"),
                    brand=item["brand"],
                    category=item["category"],
                    rating=Decimal(f"{float(item.get('rating', 4.0)):.2f}"),
                    review_count=len(reviews),
                    embedding=chunk_product_vectors[offset],
                )
                product_objects.append(product)

            db.add_all(product_objects)
            db.flush()

            review_objects = []
            chunk_review_idx = 0
            for product, item in zip(product_objects, chunk):
                for rev in item.get("reviews", []):
                    review_objects.append(
                        ProductReview(
                            product_id=product.id,
                            author_name=rev.get("author", "Verified Buyer"),
                            rating=int(rev["rating"]),
                            title=rev["title"],
                            comment=rev["comment"],
                            helpful_votes=int(rev.get("votes", 0)),
                            embedding=chunk_review_vectors[chunk_review_idx],
                        )
                    )
                    chunk_review_idx += 1
                    total_reviews += 1

            if review_objects:
                db.add_all(review_objects)
                db.flush()

            db.expunge_all()
            del chunk_product_texts, chunk_review_texts, chunk_product_vectors, chunk_review_vectors
            del product_objects, review_objects
            gc.collect()

            done_count = min(start + batch_size, total_products)
            if done_count % 500 == 0 or done_count == total_products:
                print(f"Seeded {done_count}/{total_products} products ({total_reviews} reviews)...")

    build_indexes()
    print(f"Seed complete: {len(catalogue)} products, {total_reviews} reviews, {len(policy_sections)} policy sections.")


def build_indexes():
    print("Building TSVECTOR full-text search & pgvector HNSW indexes...")
    with engine.begin() as conn:
        # Disable parallel index workers so Postgres does not exceed container /dev/shm (64 MB on Railway).
        conn.execute(text("SET LOCAL max_parallel_maintenance_workers = 0;"))
        conn.execute(text("SET LOCAL maintenance_work_mem = '32MB';"))

        if conn.execute(text("SELECT 1 FROM products WHERE search_vector IS NULL LIMIT 1;")).first():
            conn.execute(
                text(
                    """
                    UPDATE products p
                    SET search_vector = to_tsvector(
                        'english',
                        coalesce(p.title, '') || ' ' ||
                        coalesce(p.brand, '') || ' ' ||
                        coalesce(p.category, '') || ' ' ||
                        coalesce(p.description, '') || ' ' ||
                        coalesce(p.attributes::text, '') || ' ' ||
                        coalesce(p.tags::text, '') || ' ' ||
                        coalesce(r.review_text, '')
                    )
                    FROM (
                        SELECT
                            pr.product_id,
                            string_agg(coalesce(pr.title, '') || ' ' || coalesce(pr.comment, ''), ' ') AS review_text
                        FROM product_reviews pr
                        GROUP BY pr.product_id
                    ) r
                    WHERE p.id = r.product_id AND p.search_vector IS NULL;
                    """
                )
            )
            conn.execute(
                text(
                    """
                    UPDATE products
                    SET search_vector = to_tsvector(
                        'english',
                        coalesce(title, '') || ' ' ||
                        coalesce(brand, '') || ' ' ||
                        coalesce(category, '') || ' ' ||
                        coalesce(description, '') || ' ' ||
                        coalesce(attributes::text, '') || ' ' ||
                        coalesce(tags::text, '')
                    )
                    WHERE search_vector IS NULL;
                    """
                )
            )

        if conn.execute(text("SELECT 1 FROM policy_sections WHERE search_vector IS NULL LIMIT 1;")).first():
            conn.execute(
                text(
                    """
                    UPDATE policy_sections
                    SET search_vector = to_tsvector(
                        'english',
                        coalesce(section_code, '') || ' ' ||
                        coalesce(category, '') || ' ' ||
                        coalesce(title, '') || ' ' ||
                        coalesce(content, '')
                    )
                    WHERE search_vector IS NULL;
                    """
                )
            )

        conn.execute(text("CREATE INDEX IF NOT EXISTS ix_products_embedding_hnsw ON products USING hnsw (embedding vector_cosine_ops);"))
        conn.execute(text("CREATE INDEX IF NOT EXISTS ix_reviews_embedding_hnsw ON product_reviews USING hnsw (embedding vector_cosine_ops);"))
        conn.execute(text("CREATE INDEX IF NOT EXISTS ix_policy_embedding_hnsw ON policy_sections USING hnsw (embedding vector_cosine_ops);"))


def _is_database_seeded():
    try:
        with engine.connect() as conn:
            table_exists = conn.execute(text("SELECT to_regclass('public.products');")).scalar()
            if not table_exists:
                return False
            count = conn.execute(text("SELECT COUNT(*) FROM products;")).scalar() or 0
            if count > 0:
                print(f"Database already seeded ({count} products). Ensuring indexes...")
                return True
    except Exception:
        return False
    return False


if __name__ == "__main__":
    if "--if-empty" in sys.argv and _is_database_seeded():
        build_indexes()
        raise SystemExit(0)
    seed_database()
