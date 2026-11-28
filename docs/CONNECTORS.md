# Connecteurs externes (Facebook, Instagram, Google Maps, TikTok)

**État : architecture et interface prêtes, aucune synchronisation implémentée, aucune connexion simulée.** L'API (`GET /connectors`) renvoie `not_configured` tant que les variables d'environnement officielles sont absentes ; `POST /connectors/{kind}/sync` répond 409 (non configuré) ou 501 (non implémenté).

| Connecteur | Variables | API officielle | Remarques |
|---|---|---|---|
| Google Maps | `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | Google Business Profile API (avis) | accès soumis à approbation Google ; scope `business.manage` |
| Facebook | `META_APP_ID`, `META_APP_SECRET` | Meta Graph API (Pages) | App Review requis (`pages_read_user_content`…) |
| Instagram | `META_APP_ID`, `META_APP_SECRET` | Instagram Graph API | compte professionnel lié à une page ; App Review |
| TikTok | `TIKTOK_CLIENT_KEY`, `TIKTOK_CLIENT_SECRET` | TikTok for Developers | accès aux commentaires soumis à approbation |

Pour implémenter un connecteur : (1) obtenir les accès ; (2) ajouter OAuth (`/connectors/{kind}/authorize` + callback) ; (3) stocker les tokens **chiffrés** dans `data_sources.config` (jamais en clair, jamais renvoyés par l'API) ; (4) écrire `integrations/<kind>.py` produisant des lignes au format de `data_engineering.cleaning` ; (5) passer par le même dédoublonnage et le même pipeline que les imports ; (6) planifier la synchronisation automatique (tâche périodique) et renseigner `last_sync_at`.
