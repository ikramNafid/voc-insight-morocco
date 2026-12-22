"""Architecture des connecteurs externes. AUCUNE connexion n'est simulée : tant que les identifiants officiels
ne sont pas configurés, le statut reste `not_configured` et la synchronisation est refusée."""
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
    "google_maps": ConnectorSpec("google_maps", "Google Maps (Apify)", ["APIFY_API_TOKEN"], [],
                                 "Import des avis Google Maps via Apify. La synchronisation automatique reste indisponible."),
    "facebook": ConnectorSpec("facebook", "Facebook Pages", ["META_APP_ID", "META_APP_SECRET"], ["pages_show_list", "pages_read_engagement", "pages_read_user_content"],
                              "Meta Graph API — App Review requis pour les permissions de lecture des commentaires."),
    "instagram": ConnectorSpec("instagram", "Instagram (compte professionnel)", ["META_APP_ID", "META_APP_SECRET"], ["instagram_basic", "instagram_manage_comments"],
                               "Instagram Graph API — compte professionnel lié à une page Facebook, App Review requis."),
    "tiktok": ConnectorSpec("tiktok", "TikTok", ["TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET"], ["video.list", "comment.list"],
                            "TikTok for Developers — l'accès aux commentaires est soumis à approbation."),
}


def configured(kind: str) -> bool:
    if kind == "google_maps":
        return bool(settings.APIFY_API_TOKEN.strip())
    return all(os.getenv(v) for v in SPECS[kind].env_vars)
