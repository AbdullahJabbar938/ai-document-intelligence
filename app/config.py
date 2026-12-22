from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # Google Gemini
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    gemini_embedding_model: str = "gemini-embedding-001"

    # Core application
    secret_key: str = "development-only-change-me-before-deploying-please"
    database_url: str = "sqlite:///./data/app.db"
    app_base_url: str = "http://127.0.0.1:8000"
    environment: str = "development"
    allow_registration: bool = True
    max_upload_mb: int = 15
    max_chunks_per_document: int = 500
    access_token_minutes: int = 15
    refresh_token_days: int = 30
    cookie_secure: bool = False
    auth_dev_return_otp: bool = True
    local_storage_dir: str = "data/uploads"

    # Resend transactional email
    resend_api_key: str = ""
    email_from: str = "DocMind <onboarding@resend.dev>"

    # Google OAuth 2.0
    google_client_id: str = ""
    google_client_secret: str = ""
    google_redirect_uri: str = ""

    # Cloudflare R2 / S3-compatible object storage
    r2_account_id: str = ""
    r2_access_key_id: str = ""
    r2_secret_access_key: str = ""
    r2_bucket_name: str = ""
    r2_endpoint_url: str = ""

    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore",
        case_sensitive=False,
    )

    @property
    def is_production(self) -> bool:
        return self.environment.lower() == "production"

    @property
    def google_callback_url(self) -> str:
        return self.google_redirect_uri or f"{self.app_base_url.rstrip('/')}/api/auth/google/callback"


settings = Settings()
