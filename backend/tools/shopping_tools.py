import json
import re
from decimal import Decimal
from typing import Literal, Optional

from langchain_core.tools import tool

from backend.database.connection import get_db_session
from backend.services.policy_search import search_policy as lookup_policy
from backend.services.product_details import get_product_details as fetch_product_details
from backend.services.product_search import run_product_search

PolicyCategoryType = Literal["returns", "shipping", "warranty"]

_ALLOWED_SPEC_KEYS = {"color", "material", "ram", "storage", "size", "fit", "occasion", "processor", "display"}

def _parse_specs(specs):
    parsed = {}
    if not specs or not isinstance(specs, str):
        return parsed

    for part in re.split(r"[,;]+", specs):
        chunk = part.strip()
        if not chunk:
            continue
        if "=" in chunk or ":" in chunk:
            separator = "=" if "=" in chunk else ":"
            raw_key, raw_val = chunk.split(separator, 1)
            key = raw_key.strip().lower().replace(" ", "_")
            val = raw_val.strip()
            if val:
                target_key = key if key in _ALLOWED_SPEC_KEYS else "extra_spec"
                parsed[target_key] = val
        else:
            existing = parsed.get("extra_spec", "")
            parsed["extra_spec"] = f"{existing} {chunk}".strip()
    return parsed


def _format_product_item(product):
    return {
        "pid": product["id"],
        "citation": f"[PID:{product['id']}]",
        "title": product["title"],
        "brand": product["brand"],
        "category": product["category"],
        "price": product["price"],
        "price_formatted": f"₹{product['price']:,.2f}",
        "stock_status": product["stock_status"],
        "rating": product["rating"],
        "attributes": product["attributes"],
    }


@tool
def search_catalogue(
    query: Optional[str] = None,
    category: Optional[str] = None,
    brand: Optional[str] = None,
    min_price: Optional[float] = None,
    max_price: Optional[float] = None,
    min_rating: Optional[float] = None,
    in_stock_only: bool = False,
    color: Optional[str] = None,
    material: Optional[str] = None,
    specs: Optional[str] = None,
    limit: int = 6,
):
    """
    Search the 5,000-product catalogue using hybrid keyword + pgvector semantic search, Cross-Encoder reranking, and tiered fallback.
    Put core product nouns/use-case keywords in `query`, broad department in `category` if clear, `color`/`material` in their args,
    and any extra variant specs (ram, storage, size, fit, occasion, processor, display) as a compact string in `specs` (e.g. "ram=16GB, storage=512GB SSD").
    """
    try:
        clean_query = re.sub(r"\s+", " ", query).strip()[:100] if query else None
        attributes = _parse_specs(specs)
        if color and color.strip():
            attributes["color"] = color.strip()
        if material and material.strip():
            attributes["material"] = material.strip()

        with get_db_session() as db:
            search_result = run_product_search(
                db=db,
                query=clean_query,
                category=category,
                brand=brand,
                min_price=Decimal(str(min_price)) if min_price is not None else None,
                max_price=Decimal(str(max_price)) if max_price is not None else None,
                min_rating=Decimal(str(min_rating)) if min_rating is not None else None,
                in_stock_only=in_stock_only,
                attributes=attributes or None,
                limit=min(max(limit, 1), 12),
            )

        products_out = []
        for product in search_result.get("products", []):
            products_out.append(_format_product_item(product))

        variants_out = []
        for variant in search_result.get("sibling_variants", []):
            variants_out.append(_format_product_item(variant))

        return json.dumps(
            {
                "status": search_result.get("status", "ok"),
                "match_type": search_result.get("match_type", "exact"),
                "top_similarity": search_result.get("top_similarity", 0.0),
                "close_match_count": search_result.get("close_match_count", len(products_out)),
                "attribute_fallback": search_result.get("attribute_fallback", False),
                "relaxed_constraints": search_result.get("relaxed_constraints", []),
                "fallback_note": search_result.get("fallback_note"),
                "products": products_out,
                "sibling_variants": variants_out,
            },
            separators=(",", ":"),
        )
    except Exception as exc:
        return json.dumps({"status": "error", "message": f"Catalogue search failed: {exc}", "products": []})


@tool
def get_product_details(identifier: str, review_topic: Optional[str] = None):
    """
    Retrieve authoritative specs, price, stock status, and verified buyer reviews for a product by ID, slug, or title keyword.
    Set `review_topic` to 'summary', 'best', 'worst', or a specific aspect (e.g. 'battery', 'comfort').
    """
    try:
        with get_db_session() as db:
            details = fetch_product_details(db, identifier, review_topic=review_topic)
            if not details:
                return json.dumps(
                    {"status": "not_found", "message": f"No product matching '{identifier}' exists in our catalogue."}
                )

            payload = {
                "status": "ok",
                "pid": details["id"],
                "citation": f"[PID:{details['id']}]",
                "title": details["title"],
                "brand": details["brand"],
                "category": details["category"],
                "description": details["description"],
                "price": details["price"],
                "price_formatted": f"₹{details['price']:,.2f}",
                "stock_status": details["stock_status"],
                "rating": f"{details['rating']}/5.0 ({details['review_count']} reviews)",
                "attributes": details["attributes"],
            }
            if review_topic:
                payload["review_topic"] = review_topic
                cited_reviews = []
                for review in details.get("customer_reviews", []):
                    review_entry = dict(review)
                    review_entry["citation"] = f"[PID:{details['id']}, REV:{review['review_id']}]"
                    cited_reviews.append(review_entry)
                payload["customer_reviews"] = cited_reviews
            return json.dumps(payload, separators=(",", ":"))
    except Exception as exc:
        return json.dumps({"status": "error", "message": f"Product lookup failed: {exc}"})


@tool
def search_policy(query: str, category: Optional[PolicyCategoryType] = None):
    """Search the official Store Policy document for returns, shipping, and warranty rules."""
    try:
        with get_db_session() as db:
            sections = lookup_policy(db, query=query, category=category, limit=3)
            if not sections:
                return json.dumps({"status": "not_found", "sections": []})

            formatted_sections = []
            for section in sections:
                formatted_sections.append(
                    {
                        "citation": f"[POLICY:{section['section_code']}]",
                        "section_code": section["section_code"],
                        "category": section["category"],
                        "title": section["title"],
                        "content": section["content"],
                    }
                )
            return json.dumps({"status": "ok", "sections": formatted_sections}, separators=(",", ":"))
    except Exception as exc:
        return json.dumps({"status": "error", "message": f"Policy lookup failed: {exc}", "sections": []})


ALL_SHOPPING_TOOLS = [search_catalogue, get_product_details, search_policy]
