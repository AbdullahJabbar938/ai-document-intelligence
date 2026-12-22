from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_embedding_model: str = "gemini-embedding-001"
    secret_key: str = "development-only-change-me-before-deploying-please"
    database_url: str = "sqlite:///./data/app.db"
    max_upload_mb: int = 15
    max_chunks_per_document: int = 500
    allow_registration: bool = True
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", case_sensitive=False)


settings = Settings()
