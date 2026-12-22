"""Small, additive compatibility migration for existing DocMind databases.

Only nullable/new columns and new tables/indexes are added. Existing rows, password
hashes, documents and embeddings are not rewritten or deleted.
"""
from sqlalchemy import inspect, text
from app.database import engine, Base


def upgrade_schema() -> None:
    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())

    additions = {
        "users": {
            "email_verified": "BOOLEAN NOT NULL DEFAULT TRUE",
            "google_sub": "VARCHAR(255)",
            "avatar_url": "VARCHAR(1000)",
            "updated_at": "TIMESTAMP",
        },
        "documents": {
            "storage_key": "VARCHAR(1000)",
            "checksum": "VARCHAR(64)",
            "folder_name": "VARCHAR(120) NOT NULL DEFAULT 'General'",
        },
    }

    with engine.begin() as conn:
        for table, columns in additions.items():
            if table not in existing_tables:
                continue
            existing_columns = {column["name"] for column in inspect(conn).get_columns(table)}
            for name, ddl in columns.items():
                if name not in existing_columns:
                    conn.execute(text(f'ALTER TABLE "{table}" ADD COLUMN "{name}" {ddl}'))

    # New tables are created after the old tables receive their new columns.
    import app.models  # noqa: F401
    Base.metadata.create_all(bind=engine)

    with engine.begin() as conn:
        conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ix_users_google_sub ON users (google_sub)"))
        conn.execute(text("CREATE INDEX IF NOT EXISTS ix_documents_user_checksum ON documents (user_id, checksum)"))
