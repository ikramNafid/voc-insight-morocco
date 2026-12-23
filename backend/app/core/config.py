from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    DATABASE_URL: str = "postgresql+psycopg2://voc:voc@localhost:5432/voc"
    SECRET_KEY: str = "change-me-in-production"
    CREDENTIALS_ENCRYPTION_KEY: str = ""
    ACCESS_TOKEN_MINUTES: int = 60 * 12
    RESET_TOKEN_MINUTES: int = 30
    CORS_ORIGINS: str = "http://localhost:5173"
    UPLOAD_DIR: str = "./uploads"
    MAX_UPLOAD_MB: int = 20
    WEIGHTS_DIR: str = "app/nlp/weights"
    SUPERADMIN_EMAIL: str = "admin@vocinsight.ma"
    SUPERADMIN_PASSWORD: str = "ChangeMe!2026"
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM: str = "no-reply@vocinsight.ma"
    FRONTEND_URL: str = "http://localhost:5173"
    DEV_EXPOSE_RESET_TOKEN: bool = True

    # Apify
    APIFY_API_TOKEN: str = ""
    APIFY_ACTOR_ID: str = "compass~google-maps-reviews-scraper"
    APIFY_TIMEOUT_SECONDS: int = 300
    APIFY_POLL_INTERVAL_SECONDS: int = 5


settings = Settings()
