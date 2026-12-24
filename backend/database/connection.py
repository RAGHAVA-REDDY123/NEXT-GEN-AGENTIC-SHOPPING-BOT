import os
import sys
from contextlib import contextmanager
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

project_root = Path(__file__).resolve().parents[2]
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

root_env = project_root / ".env"
if root_env.exists():
    load_dotenv(dotenv_path=root_env)
else:
    load_dotenv()

def _normalize_database_url(raw_url):
    if not raw_url:
        return raw_url
    if raw_url.startswith("postgres://"):
        return "postgresql+psycopg://" + raw_url[len("postgres://"):]
    if raw_url.startswith("postgresql://"):
        return "postgresql+psycopg://" + raw_url[len("postgresql://"):]
    return raw_url


DATABASE_URL = _normalize_database_url(os.getenv("DATABASE_URL"))

engine = create_engine(
    DATABASE_URL,
    pool_size=10,
    max_overflow=20,
    pool_pre_ping=True,
    pool_recycle=300,
    connect_args={"connect_timeout": 5},
    future=True,
)
SessionLocal = sessionmaker(
    bind=engine,
    autocommit=False,
    autoflush=False,
    expire_on_commit=False,
    class_=Session,
)


class Base(DeclarativeBase):
    pass


@contextmanager
def get_db_session():
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def check_db_connection():
    try:
        with engine.begin() as conn:
            version = conn.execute(text("SELECT version();")).scalar()
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector;"))
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm;"))
            has_vector = conn.execute(
                text("SELECT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'vector');")
            ).scalar()

        import backend.models  # noqa: F401
        Base.metadata.create_all(bind=engine)

        return {
            "status": "connected",
            "database": engine.url.render_as_string(hide_password=True),
            "postgres_version": version,
            "pgvector_installed": bool(has_vector),
        }
    except Exception as exc:
        return {
            "status": "failed",
            "database": engine.url.render_as_string(hide_password=True),
            "error": str(exc),
            "pgvector_installed": False,
        }


if __name__ == "__main__":
    result = check_db_connection()
    print("Database Status:", result.get("status"), "| pgvector:", result.get("pgvector_installed"))
    if result.get("status") != "connected":
        print("Error:", result.get("error"))
        raise SystemExit(1)

    from langchain_core.messages import HumanMessage
    from backend.graph.workflow import shopping_workflow
    from backend.services.embeddings import get_embedding_model

    print("Loading embedding model...")
    get_embedding_model()

    thread_id = "terminal_session_002"
    agent_config = {"configurable": {"thread_id": thread_id}}

    print("\n=== Product & Policy Intelligence Assistant (Terminal Mode) ===")
    print("Type your question, 'reset' for a new thread, or 'exit' to quit.\n")

    seen_count = 0
    while True:
        try:
            user_query = input("You: ").strip()
        except (KeyboardInterrupt, EOFError):
            print("\nExiting...")
            break

        if not user_query or user_query.lower() in ("exit", "quit", "q"):
            print("Goodbye!")
            break

        if user_query.lower() == "reset":
            thread_id = f"terminal_session_{os.urandom(3).hex()}"
            agent_config = {"configurable": {"thread_id": thread_id}}
            seen_count = 0
            print(f"[Started fresh conversation: {thread_id}]\n")
            continue

        answer = shopping_workflow.invoke(
            {"messages": [HumanMessage(content=user_query)]},
            config=agent_config,
        )
        messages = answer.get("messages", [])
        assistant_replies = []
        for message in messages[seen_count:]:
            msg_type = getattr(message, "type", "")
            msg_text = str(getattr(message, "content", "")).strip()
            if msg_type == "ai" and msg_text:
                assistant_replies.append(msg_text)

        seen_count = len(messages)
        if assistant_replies:
            reply = "\n\n".join(assistant_replies)
        else:
            reply = "Done."
        print(f"\nAssistant:\n{reply}\n")
