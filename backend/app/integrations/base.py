"""Architecture des connecteurs externes. AUCUNE connexion n'est simulée : tant que les identifiants officiels
ne sont pas configurés, le statut reste `not_configured` et la synchronisation est refusée.

Les valeurs sont lues via `settings` (pydantic-settings) afin que le fichier `.env` fonctionne aussi
en exécution locale, et pas uniquement via `env_file` de Docker Compose.
"""
import os
from dataclasses import dataclass

from app.core.config import settings


@dataclass
class ConnectorSpec:
    kind: str
    label: str
    env_vars: list[str]
    scopes: list[str]
    docs: str
    sync_implemented: bool = False


SPECS = {
    "google_maps": ConnectorSpec("google_maps", "Google Business Profile (Maps)", ["GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET"],
                                 ["https://www.googleapis.com/auth/business.manage"],
                                 "Google Business Profile API — accès soumis à approbation de Google. Voir docs/CONNECTORS.md",
                                 sync_implemented=True),
    "facebook": ConnectorSpec("facebook", "Facebook Pages", ["META_APP_ID", "META_APP_SECRET"], ["pages_show_list", "pages_read_engagement", "pages_read_user_content"],
                              "Meta Graph API — App Review requis pour les permissions de lecture des commentaires."),
    "instagram": ConnectorSpec("instagram", "Instagram (compte professionnel)", ["META_APP_ID", "META_APP_SECRET"], ["instagram_basic", "instagram_manage_comments"],
                               "Instagram Graph API — compte professionnel lié à une page Facebook, App Review requis."),
    "tiktok": ConnectorSpec("tiktok", "TikTok", ["TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET"], ["video.list", "comment.list"],
                            "TikTok for Developers — l'accès aux commentaires est soumis à approbation."),
}


def missing_vars(kind: str) -> list[str]:
    """Noms des variables officielles absentes ou vides (jamais les valeurs)."""
    spec = SPECS[kind]
    return [v for v in spec.env_vars if not (getattr(settings, v, None) or os.getenv(v))]


def configured(kind: str) -> bool:
    """Vrai uniquement si toutes les variables officielles sont réellement renseignées."""
    return not missing_vars(kind)
