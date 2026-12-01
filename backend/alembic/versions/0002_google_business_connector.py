"""Google Business Profile connector

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-30

Migration destinée à PostgreSQL (production). Les tests utilisent SQLite avec
`Base.metadata.create_all`, qui crée directement le schéma final.

Migration idempotente et réparatrice
------------------------------------
Le démarrage FastAPI a longtemps appelé `Base.metadata.create_all()`. Ce dernier a pu
créer les tables du connecteur AVANT qu'Alembic n'enregistre la révision 0002 : la base
se retrouvait alors avec `alembic_version = 0001` et des tables déjà présentes, ce qui
faisait échouer `CREATE TABLE connector_credentials` (`DuplicateTable`).

Cette migration vérifie donc chaque objet avant de le créer :
- table absente             -> création complète ;
- table déjà présente       -> vérification de ses colonnes, puis création des index manquants ;
- colonne / index / FK       -> ajout uniquement s'ils manquent ;
- doublons incompatibles     -> erreur explicite, aucune suppression de données.

`alembic upgrade head` reste la seule commande nécessaire : elle répare l'état dérivé
et enregistre 0002. Aucune table ni donnée existante n'est supprimée par l'upgrade.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect as sa_inspect


revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


REQUIRED_COLUMNS = {
    "connector_credentials": {
        "id", "company_id", "kind", "connected_by_user_id", "access_token_enc", "refresh_token_enc",
        "token_expires_at", "scopes", "status", "created_at", "updated_at",
    },
    "data_source_locations": {
        "id", "company_id", "data_source_id", "external_id", "account_id", "title", "address",
        "is_selected", "created_at", "updated_at",
    },
    "connector_sync_runs": {
        "id", "company_id", "data_source_id", "kind", "status", "total_fetched", "imported", "updated",
        "duplicates", "error", "report", "triggered_by", "started_at", "finished_at",
    },
    "oauth_states": {
        "id", "state_hash", "company_id", "user_id", "kind", "expires_at", "used", "created_at",
    },
    # Colonnes minimales attendues de la table historique (créée par 0001).
    "feedbacks": {
        "id", "company_id", "import_job_id", "source", "original_text", "cleaned_text", "text_hash",
        "feedback_date", "rating", "language", "status", "created_at",
    },
}


# ---------------------------------------------------------------------------
# Aides d'inspection : un inspecteur neuf à chaque appel (pas de cache après DDL)
# ---------------------------------------------------------------------------

def _insp():
    return sa_inspect(op.get_bind())


def _table_exists(table: str) -> bool:
    return table in _insp().get_table_names()


def _column_names(table: str) -> set[str]:
    return {c["name"] for c in _insp().get_columns(table)}


def _index_names(table: str) -> set[str]:
    """Index explicites + contraintes d'unicité (les deux créent un index en base)."""
    insp = _insp()
    names = {i["name"] for i in insp.get_indexes(table)}
    names |= {c["name"] for c in insp.get_unique_constraints(table)}
    return names


def _foreign_key_names(table: str) -> set[str]:
    return {fk["name"] for fk in _insp().get_foreign_keys(table)}


def _require_columns(table: str) -> None:
    """Une table préexistante doit être complète ; on ne devine pas les colonnes absentes."""
    missing = REQUIRED_COLUMNS[table] - _column_names(table)
    if missing:
        raise RuntimeError(
            f"La table {table!r} existe déjà mais est incomplète (colonnes manquantes : "
            f"{', '.join(sorted(missing))}). Aucune donnée n'a été supprimée. "
            "Réparez cette table manuellement puis relancez `alembic upgrade head`."
        )


def _ensure_index(table: str, name: str, columns: list[str], *, unique: bool = False,
                  where: str | None = None) -> None:
    if name in _index_names(table):
        return
    kwargs: dict = {"unique": unique}
    if where:
        kwargs["postgresql_where"] = sa.text(where)
        kwargs["sqlite_where"] = sa.text(where)
    op.create_index(name, table, columns, **kwargs)


def _assert_no_duplicates(index_name: str, query: str, label: str) -> None:
    if index_name in _index_names("feedbacks"):
        return
    rows = op.get_bind().execute(sa.text(query)).fetchall()
    if rows:
        raise RuntimeError(
            f"Impossible de créer l'index unique {index_name!r} : des doublons existent parmi "
            f"les {label} (exemples : {rows[:5]}). Aucune donnée n'a été supprimée. "
            "Dédupliquez manuellement puis relancez `alembic upgrade head`."
        )


# ---------------------------------------------------------------------------
# Upgrade
# ---------------------------------------------------------------------------

def upgrade() -> None:
    # --- Tables du connecteur ------------------------------------------------
    if not _table_exists("connector_credentials"):
        op.create_table(
            "connector_credentials",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("company_id", sa.Integer(), nullable=False),
            sa.Column("kind", sa.String(length=30), nullable=False),
            sa.Column("connected_by_user_id", sa.Integer(), nullable=True),
            sa.Column("access_token_enc", sa.Text(), nullable=False),
            sa.Column("refresh_token_enc", sa.Text(), nullable=True),
            sa.Column("token_expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("scopes", sa.Text(), nullable=True),
            sa.Column("status", sa.String(length=20), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["connected_by_user_id"], ["users.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("company_id", "kind", name="uq_connector_credential_company_kind"),
        )
    else:
        _require_columns("connector_credentials")

    _ensure_index("connector_credentials", "ix_connector_credentials_company_id", ["company_id"])
    _ensure_index("connector_credentials", "uq_connector_credential_company_kind",
                  ["company_id", "kind"], unique=True)

    if not _table_exists("data_source_locations"):
        op.create_table(
            "data_source_locations",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("company_id", sa.Integer(), nullable=False),
            sa.Column("data_source_id", sa.Integer(), nullable=False),
            sa.Column("external_id", sa.String(length=300), nullable=False),
            sa.Column("account_id", sa.String(length=100), nullable=True),
            sa.Column("title", sa.String(length=200), nullable=False),
            sa.Column("address", sa.String(length=300), nullable=True),
            sa.Column("is_selected", sa.Boolean(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["data_source_id"], ["data_sources.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("data_source_id", "external_id", name="uq_ds_location_external"),
        )
    else:
        _require_columns("data_source_locations")

    _ensure_index("data_source_locations", "ix_data_source_locations_company_id", ["company_id"])
    _ensure_index("data_source_locations", "ix_data_source_locations_data_source_id", ["data_source_id"])
    _ensure_index("data_source_locations", "ix_ds_location_company", ["company_id"])
    _ensure_index("data_source_locations", "uq_ds_location_external",
                  ["data_source_id", "external_id"], unique=True)

    if not _table_exists("connector_sync_runs"):
        op.create_table(
            "connector_sync_runs",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("company_id", sa.Integer(), nullable=False),
            sa.Column("data_source_id", sa.Integer(), nullable=True),
            sa.Column("kind", sa.String(length=30), nullable=False),
            sa.Column("status", sa.String(length=20), nullable=False),
            sa.Column("total_fetched", sa.Integer(), nullable=False),
            sa.Column("imported", sa.Integer(), nullable=False),
            sa.Column("updated", sa.Integer(), nullable=False),
            sa.Column("duplicates", sa.Integer(), nullable=False),
            sa.Column("error", sa.Text(), nullable=True),
            sa.Column("report", sa.JSON(), nullable=True),
            sa.Column("triggered_by", sa.Integer(), nullable=True),
            sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
            sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["data_source_id"], ["data_sources.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["triggered_by"], ["users.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id"),
        )
    else:
        _require_columns("connector_sync_runs")

    _ensure_index("connector_sync_runs", "ix_connector_sync_runs_company_id", ["company_id"])
    _ensure_index("connector_sync_runs", "ix_connector_sync_company_started", ["company_id", "started_at"])
    _ensure_index("connector_sync_runs", "uq_connector_sync_running", ["company_id", "kind"],
                  unique=True, where="status = 'running'")

    if not _table_exists("oauth_states"):
        op.create_table(
            "oauth_states",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("state_hash", sa.String(length=64), nullable=False),
            sa.Column("company_id", sa.Integer(), nullable=False),
            sa.Column("user_id", sa.Integer(), nullable=False),
            sa.Column("kind", sa.String(length=30), nullable=False),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("used", sa.Boolean(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
    else:
        _require_columns("oauth_states")

    _ensure_index("oauth_states", "ix_oauth_states_company_id", ["company_id"])
    _ensure_index("oauth_states", "ix_oauth_states_state_hash", ["state_hash"], unique=True)

    # --- Extension de feedbacks ----------------------------------------------
    _require_columns("feedbacks")
    existing_columns = _column_names("feedbacks")
    feedback_columns = {
        "data_source_id": sa.Column("data_source_id", sa.Integer(), nullable=True),
        "data_source_location_id": sa.Column("data_source_location_id", sa.Integer(), nullable=True),
        "external_id": sa.Column("external_id", sa.String(length=300), nullable=True),
        "business_id": sa.Column("business_id", sa.String(length=300), nullable=True),
        "author_name": sa.Column("author_name", sa.String(length=200), nullable=True),
        "source_metadata": sa.Column("source_metadata", sa.JSON(), nullable=True),
    }
    for name, column in feedback_columns.items():
        if name not in existing_columns:
            op.add_column("feedbacks", column)

    existing_fks = _foreign_key_names("feedbacks")
    if "fk_feedbacks_data_source_id" not in existing_fks:
        op.create_foreign_key("fk_feedbacks_data_source_id", "feedbacks", "data_sources",
                              ["data_source_id"], ["id"], ondelete="SET NULL")
    if "fk_feedbacks_data_source_location_id" not in existing_fks:
        op.create_foreign_key("fk_feedbacks_data_source_location_id", "feedbacks", "data_source_locations",
                              ["data_source_location_id"], ["id"], ondelete="SET NULL")

    _ensure_index("feedbacks", "ix_feedbacks_data_source_id", ["data_source_id"])
    _ensure_index("feedbacks", "ix_feedbacks_data_source_location_id", ["data_source_location_id"])
    _ensure_index("feedbacks", "ix_feedbacks_external_id", ["external_id"])

    # L'ancienne contrainte globale empêchait deux avis identiques (même texte) et les avis sans texte.
    insp = _insp()
    old_unique_constraints = {c["name"] for c in insp.get_unique_constraints("feedbacks")}
    old_indexes = {i["name"] for i in insp.get_indexes("feedbacks")}
    if "uq_feedback_company_hash" in old_unique_constraints:
        op.drop_constraint("uq_feedback_company_hash", "feedbacks", type_="unique")
    elif "uq_feedback_company_hash" in old_indexes:
        op.drop_index("uq_feedback_company_hash", table_name="feedbacks")

    # Déduplication des imports manuels conservée...
    _assert_no_duplicates(
        "uq_feedback_company_hash_manual",
        "SELECT company_id, text_hash, count(*) AS n FROM feedbacks WHERE source = 'manual' "
        "GROUP BY company_id, text_hash HAVING count(*) > 1 LIMIT 5",
        "imports manuels",
    )
    _ensure_index("feedbacks", "uq_feedback_company_hash_manual", ["company_id", "text_hash"],
                  unique=True, where="source = 'manual'")

    # ...et un avis externe n'est stocké qu'une fois par entreprise et par source.
    _assert_no_duplicates(
        "uq_feedback_external",
        "SELECT company_id, source, external_id, count(*) AS n FROM feedbacks "
        "WHERE external_id IS NOT NULL GROUP BY company_id, source, external_id "
        "HAVING count(*) > 1 LIMIT 5",
        "avis externes",
    )
    _ensure_index("feedbacks", "uq_feedback_external", ["company_id", "source", "external_id"],
                  unique=True, where="external_id IS NOT NULL")


# ---------------------------------------------------------------------------
# Downgrade (protégé : ne casse pas une base partiellement migrée)
# ---------------------------------------------------------------------------

def downgrade() -> None:
    if _table_exists("feedbacks"):
        existing_indexes = {i["name"] for i in _insp().get_indexes("feedbacks")}
        for name in ("uq_feedback_external", "uq_feedback_company_hash_manual",
                     "ix_feedbacks_external_id", "ix_feedbacks_data_source_location_id",
                     "ix_feedbacks_data_source_id"):
            if name in existing_indexes:
                op.drop_index(name, table_name="feedbacks")

        for name in ("fk_feedbacks_data_source_location_id", "fk_feedbacks_data_source_id"):
            if name in _foreign_key_names("feedbacks"):
                op.drop_constraint(name, "feedbacks", type_="foreignkey")

        # Restaure l'ancienne contrainte uniquement si les données le permettent.
        if "uq_feedback_company_hash" not in {c["name"] for c in _insp().get_unique_constraints("feedbacks")}:
            rows = op.get_bind().execute(sa.text(
                "SELECT company_id, text_hash, count(*) AS n FROM feedbacks "
                "GROUP BY company_id, text_hash HAVING count(*) > 1 LIMIT 5"
            )).fetchall()
            if rows:
                raise RuntimeError(
                    "Downgrade impossible : plusieurs feedbacks partagent le même "
                    f"(company_id, text_hash) (exemples : {rows[:5]}). Aucune donnée n'a été "
                    "supprimée. Dédupliquez manuellement avant de rétrograder."
                )
            op.create_unique_constraint("uq_feedback_company_hash", "feedbacks", ["company_id", "text_hash"])

        existing_columns = _column_names("feedbacks")
        for name in ("source_metadata", "author_name", "business_id", "external_id",
                     "data_source_location_id", "data_source_id"):
            if name in existing_columns:
                op.drop_column("feedbacks", name)

    for table in ("oauth_states", "connector_sync_runs", "data_source_locations", "connector_credentials"):
        if _table_exists(table):
            op.drop_table(table)
