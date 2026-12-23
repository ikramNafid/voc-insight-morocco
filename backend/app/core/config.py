from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    DATABASE_URL: str = "postgresql+psycopg2://voc:voc@localhost:5432/voc"
    SECRET_KEY: str = "change-me-in-production"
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
    # Recommandations reformulées par Gemini (désactivées par défaut ; la clé n'est jamais codée en dur ni exposée)
    GEMINI_API_KEY: SecretStr = SecretStr("")
    GEMINI_MODEL: str = ""
    LLM_RECOMMENDATIONS_ENABLED: bool = False
    LLM_SEND_EXCERPTS: bool = False
    GEMINI_TIMEOUT_SECONDS: int = Field(20, ge=1, le=25)
    GEMINI_MAX_RETRIES: int = Field(1, ge=0, le=2)
    GEMINI_TEMPERATURE: float = Field(0.3, ge=0.0, le=1.0)

    # Apify
    APIFY_API_TOKEN: str = ""
    APIFY_ACTOR_ID: str = "compass~google-maps-reviews-scraper"
    APIFY_TIMEOUT_SECONDS: int = 300
    APIFY_POLL_INTERVAL_SECONDS: int = 5


settings = Settings()
