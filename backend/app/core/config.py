from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    DATABASE_URL: str = "postgresql+psycopg2://voc:voc@localhost:5432/voc"
    # Filet de sécurité réservé au développement / aux tests SQLite. En production PostgreSQL,
    # le schéma est géré exclusivement par Alembic (`alembic upgrade head`).
    AUTO_CREATE_SCHEMA: bool = False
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

    # Connecteurs officiels (laisser vide tant que les accès ne sont pas obtenus).
    GOOGLE_CLIENT_ID: str = ""
    GOOGLE_CLIENT_SECRET: str = ""
    GOOGLE_REDIRECT_URI: str = "http://localhost:8000/api/v1/connectors/google_maps/oauth/callback"
    GOOGLE_API_TIMEOUT_SECONDS: int = 30
    # Google Maps Platform — Places API (New). Clé API serveur uniquement, jamais exposée au frontend.
    GOOGLE_MAPS_API_KEY: str = ""
    GOOGLE_PLACES_TIMEOUT_SECONDS: int = 15
    # Apify — fournisseur externe. Token côté serveur uniquement.
    APIFY_API_TOKEN: str = ""
    APIFY_ACTOR_ID: str = "eRE62A9SG55MOA3Rk"
    APIFY_API_TIMEOUT_SECONDS: int = 60
    # Garde-fou: la collecte/export d'avis Google via Apify reste bloqué tant que les droits
    # d'utilisation ne sont pas explicitement validés côté projet.
    APIFY_ALLOW_GOOGLE_REVIEWS_COLLECTION: bool = False
    META_APP_ID: str = ""
    META_APP_SECRET: str = ""
    TIKTOK_CLIENT_KEY: str = ""
    TIKTOK_CLIENT_SECRET: str = ""
    # Clé dédiée au chiffrement des jetons OAuth. Si vide, une clé est dérivée de SECRET_KEY.
    # Changer cette valeur invalide les jetons déjà stockés (reconnexion nécessaire).
    TOKEN_ENCRYPTION_KEY: str = ""


settings = Settings()
