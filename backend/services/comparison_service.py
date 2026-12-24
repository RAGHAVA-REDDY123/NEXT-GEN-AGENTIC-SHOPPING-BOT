import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from dotenv import load_dotenv
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_groq import ChatGroq

from backend.database.connection import get_db_session
from backend.services.product_details import get_product_details

root_env = Path(__file__).resolve().parents[2] / ".env"
if root_env.exists():
    load_dotenv(dotenv_path=root_env)

COMPARISON_PATTERNS = [
    r"\bcompare\b",
    r"\bcomparison\b",
    r"\bversus\b",
    r"\bvs\.?\b",
    r"\bdifference\s+between\b",
    r"\bwhich\s+(?:is\s+)?better\b",
    r"\bbetter\s+than\b",
    r"\bcompared\s+to\b",
]
COMPARISON_REGEX = re.compile("|".join(COMPARISON_PATTERNS), re.IGNORECASE)


def is_comparison_query(query):
    if not query or not isinstance(query, str):
        return False
    return bool(COMPARISON_REGEX.search(query.strip()))


COMPARISON_SYSTEM_PROMPT = """You are a grounded Product Comparison Advisor.
Compare the provided products strictly using the verified catalog and buyer review facts below.
MANDATORY RULES:
1. Cite product IDs in [PID:<id>] format on every factual claim and price.
2. Quote ONLY the exact prices, specs, ratings, and stock statuses provided in the catalog block.
3. When customer reviews are included (or the user asks to compare based on reviews), compare verified buyer feedback and cite quotes as [PID:<id>, REV:<review_id>].
4. Structure clearly: Executive Verdict, Markdown Comparison Table, Key Differences, and Pros & Cons."""


class ComparisonPipeline:
    def __init__(self):
        self._llm = None
        self._extractor_llm = None
        self.fast_patterns = [
            re.compile(r"compare\s+features\s+(?:of\s+)?([^,]+?)\s+(?:and|vs\.?|versus|to)\s+([^,]+?)(?:\?|$)", re.IGNORECASE),
            re.compile(r"(?:compare|comparison)(?:\s+(?:the\s+)?(?:specs|specifications)?(?:\s+(?:of|between|btw))?)?\s+([^,]+?)\s+(?:and|vs\.?|versus|with|to)\s+([^,]+?)(?:\?|$)", re.IGNORECASE),
            re.compile(r"(?:what\s+is\s+the\s+)?difference\s+between\s+([^,]+?)\s+and\s+([^,]+?)(?:\?|$)", re.IGNORECASE),
            re.compile(r"which\s+(?:is\s+better|one\s+to\s+buy)(?:\s+between)?\s+([^,]+?)\s+(?:or|and)\s+([^,]+?)(?:\?|$)", re.IGNORECASE),
            re.compile(r"(?:is\s+)?([^,]+?)\s+better\s+than\s+([^,]+?)(?:\?|$)", re.IGNORECASE),
            re.compile(r"^([^,]+?)\s+(?:vs\.?|versus)\s+([^,]+?)(?:\?|$)", re.IGNORECASE),
        ]

    @property
    def llm(self):
        if self._llm is None:
            self._llm = ChatGroq(
                model=os.getenv("GROQ_MODEL_NAME", "openai/gpt-oss-20b"),
                temperature=0.0,
                streaming=True,
                api_key=os.getenv("GROQ_API_KEY"),
            )
        return self._llm

    @property
    def extractor_llm(self):
        if self._extractor_llm is None:
            self._extractor_llm = ChatGroq(
                model=os.getenv("GROQ_MODEL_NAME", "openai/gpt-oss-20b"),
                temperature=0.0,
                streaming=False,
                disable_streaming=True,
                api_key=os.getenv("GROQ_API_KEY"),
            )
        return self._extractor_llm

    def _extract_entities_regex(self, query):
        text = query.strip()
        for pattern in self.fast_patterns:
            match = pattern.search(text)
            if match:
                first_item = re.sub(r"^(?:the\s+)", "", match.group(1).strip(), flags=re.IGNORECASE).strip()
                second_item = re.sub(r"^(?:the\s+)", "", match.group(2).strip(), flags=re.IGNORECASE).strip()
                if first_item and second_item:
                    return [first_item, second_item]
        return None

    def _format_history_context(self, history):
        if not history:
            return ""
        context_lines = []
        for msg in history:
            msg_type = getattr(msg, "type", "")
            if msg_type in ("human", "user", "ai"):
                content = str(getattr(msg, "content", "")).strip()
                if content:
                    role_label = "User" if msg_type in ("human", "user") else "Assistant"
                    context_lines.append(f"{role_label}: {content[:1500]}")
        return "\n\n".join(context_lines[-6:])

    def extract_entities(self, query, history=None):
        regex_items = self._extract_entities_regex(query)
        if regex_items:
            if history:
                for item in regex_items:
                    if item.isdigit():
                        return self._extract_entities_with_llm(query, history=history)
            return regex_items
        return self._extract_entities_with_llm(query, history=history)

    def _extract_entities_with_llm(self, query, history=None):
        context_block = self._format_history_context(history)
        prompt = (
            "Extract the 2 products the user wants to compare from User Query and Recent Conversation.\n"
            "Rules:\n"
            "1. Return ONLY a JSON array of 2 strings, using exact PID:<id> tokens from Recent Conversation whenever available (otherwise product names).\n"
            "2. If Recent Conversation contains a list or table of products:\n"
            "   - If the user refers to 'above 2 products', 'first two', 'top 2', 'these two', or 'them', select the first 2 products in the most recent product list.\n"
            "   - If the user writes row numbers like '1 and 2', resolve them to the PID:<id> tokens from row #1 and row #2 in that list (never output the row numbers themselves).\n"
            "   - If the user writes explicit catalog PIDs that appear in Recent Conversation or multi-digit IDs, output them as PID:<id>.\n"
            "   - For follow-ups asking to compare by a specific aspect (such as reviews or battery), reuse the 2 products most recently compared or listed.\n"
            "3. Fix obvious minor typos in product names.\n"
            "4. Return [] ONLY if neither User Query nor Recent Conversation mentions any products.\n"
        )
        if context_block:
            prompt += f"\nRecent Conversation:\n{context_block}\n"
        prompt += f"\nUser Query: {query.strip()}"

        llm_reply = str(self.extractor_llm.invoke([HumanMessage(content=prompt)]).content).strip()
        json_match = re.search(r"\[.*?\]", llm_reply, re.DOTALL)
        if json_match:
            try:
                parsed = json.loads(json_match.group(0))
                if isinstance(parsed, list):
                    items = []
                    for item in parsed[:2]:
                        text_val = str(item).strip()
                        if text_val and text_val.lower() not in ("product 1", "product 2"):
                            items.append(text_val)
                    if len(items) == 2:
                        return items
            except ValueError:
                return None
        return None

    def _fetch_single_product(self, name_or_id):
        with get_db_session() as db:
            details = get_product_details(db, name_or_id.strip(), review_topic="summary")
            if not details:
                return None
            return {
                "id": details["id"],
                "title": details["title"],
                "brand": details["brand"],
                "category": details["category"],
                "price": float(details["price"]),
                "rating": float(details["rating"]),
                "review_count": details["review_count"],
                "stock_status": details["stock_status"],
                "attributes": details.get("attributes") or {},
                "customer_reviews": details.get("customer_reviews", []),
            }

    def fetch_products_parallel(self, entities):
        worker_count = min(max(len(entities), 1), 4)
        with ThreadPoolExecutor(max_workers=worker_count) as executor:
            raw_results = list(executor.map(self._fetch_single_product, entities))

        found_products = []
        for item in raw_results:
            if item is not None:
                found_products.append(item)
        return found_products

    def build_comparison_table(self, product_one, product_two):
        price_diff = abs(product_one["price"] - product_two["price"])
        if product_one["price"] < product_two["price"]:
            price_advantage = f"{product_one['title']} [PID:{product_one['id']}] is cheaper by ₹{price_diff:,.2f}"
        elif product_two["price"] < product_one["price"]:
            price_advantage = f"{product_two['title']} [PID:{product_two['id']}] is cheaper by ₹{price_diff:,.2f}"
        else:
            price_advantage = "Identical pricing"

        all_keys = list(product_one["attributes"].keys())
        for key in product_two["attributes"].keys():
            if key not in all_keys:
                all_keys.append(key)

        table_lines = [
            f"| Attribute | {product_one['title']} `[PID:{product_one['id']}]` | {product_two['title']} `[PID:{product_two['id']}]` |",
            "| :--- | :--- | :--- |",
            f"| **Brand** | {product_one['brand']} | {product_two['brand']} |",
            f"| **Price** | ₹{product_one['price']:,.2f} | ₹{product_two['price']:,.2f} |",
            f"| **Stock Status** | {product_one['stock_status']} | {product_two['stock_status']} |",
            f"| **Rating** | {product_one['rating']}/5.0 ({product_one['review_count']} reviews) | {product_two['rating']}/5.0 ({product_two['review_count']} reviews) |",
        ]
        for key in all_keys:
            val_one = product_one["attributes"].get(key, "N/A")
            val_two = product_two["attributes"].get(key, "N/A")
            table_lines.append(f"| **{key}** | {val_one} | {val_two} |")

        return {"price_advantage": price_advantage, "markdown_table": "\n".join(table_lines)}

    def run(self, query, entities=None, history=None):
        used_llm = False
        if not entities:
            regex_candidate = self._extract_entities_regex(query)
            entities = self.extract_entities(query, history=history)
            if entities != regex_candidate:
                used_llm = True

        if not entities or len(entities) < 2:
            return {
                "content": "Please tell me which two products (by name or PID) you want to compare.",
                "products": [],
            }

        products = self.fetch_products_parallel(entities)
        if len(products) < 2 and not used_llm:
            llm_entities = self._extract_entities_with_llm(query, history=history)
            if llm_entities and llm_entities != entities:
                entities = llm_entities
                products = self.fetch_products_parallel(entities)

        if len(products) < 2:
            missing = entities[1] if len(products) == 1 else f"{entities[0]} and {entities[1]}"
            found_note = f"I found **{products[0]['title']}** `[PID:{products[0]['id']}]`, but " if products else ""
            return {
                "content": f"I don't have both requested items in our catalogue. {found_note}I could not find `{missing}` in our current snapshot.",
                "products": products,
            }

        product_one = products[0]
        product_two = products[1]
        analysis = self.build_comparison_table(product_one, product_two)

        try:
            messages = [
                SystemMessage(content=COMPARISON_SYSTEM_PROMPT),
                HumanMessage(
                    content=(
                        f"User Query: {query}\n\n"
                        f"Price Difference: {analysis['price_advantage']}\n\n"
                        f"Verified Comparison Table:\n{analysis['markdown_table']}\n\n"
                        f"Verified Product JSONs:\n{json.dumps(products, separators=(',', ':'))}"
                    )
                ),
            ]
            content = str(self.llm.invoke(messages).content)
        except Exception:
            content = f"### Comparison\n\n- {analysis['price_advantage']}\n\n{analysis['markdown_table']}"

        return {"content": content, "products": products}


comparison_pipeline = ComparisonPipeline()
