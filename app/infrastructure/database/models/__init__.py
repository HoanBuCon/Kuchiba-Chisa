"""
SQLAlchemy models package.
Importing this module must load ALL models so that Alembic's `target_metadata`
can auto-detect the entire schema during migrations.
"""

from app.infrastructure.database.models.account import (
    AccountIdentityModel,
    AccountModel,
    AccountTokenModel,
    AuthSessionModel,
)
from app.infrastructure.database.models.admin_audit_event import AdminAuditEventModel
from app.infrastructure.database.models.admin_mfa import (
    AdminMfaFactorModel,
    AdminRecoveryCodeModel,
    AdminStepUpModel,
)
from app.infrastructure.database.models.admin_session import AdminSessionModel
from app.infrastructure.database.models.background_job import DurableBackgroundJobModel
from app.infrastructure.database.models.base import Base
from app.infrastructure.database.models.conversation import Conversation
from app.infrastructure.database.models.emotion_state import EmotionState
from app.infrastructure.database.models.erasure_job import ErasureJobModel
from app.infrastructure.database.models.ingestion import (
    AliasModel,
    ChunkStateModel,
    CorpusReleaseAuditEventModel,
    CorpusReleaseModel,
    CorpusReleaseQualityReportModel,
    EntityModel,
    EntityRelationshipModel,
    IngestionMetricModel,
    IngestionSourceAuditEventModel,
    IngestionSourceModel,
    PipelineEventModel,
    PipelineJobModel,
    WikiSyncStateModel,
)
from app.infrastructure.database.models.knowledge import (
    KbAliasModel,
    KbEntityModel,
    KbGlossaryModel,
    KbLocationEdgeModel,
    KbQuestModel,
)
from app.infrastructure.database.models.lore_parent import LoreParentModel
from app.infrastructure.database.models.memory_fact import MemoryFactModel
from app.infrastructure.database.models.memory_metadata import MemoryMetadata, MemoryType
from app.infrastructure.database.models.message import Message, MessageRole
from app.infrastructure.database.models.owned_schema import (
    discord_interactions,
    discord_users,
    guild_clear_cutoffs,
    guild_settings,
    legacy_affection_logs,
    legacy_emotional_states,
)
from app.infrastructure.database.models.privacy import (
    PrivacyPolicyAuditModel,
    UserPrivacyPreferenceModel,
)
from app.infrastructure.database.models.role_assignment import RoleAssignmentModel
from app.infrastructure.database.models.thread import (
    ChannelModeCeilingModel,
    CoreMemoryConsolidationModel,
    CoreMemoryModel,
    ThreadModel,
    ThreadSummaryModel,
    ThreadTurnModel,
)
from app.infrastructure.database.models.user import User
from app.infrastructure.database.models.user_stats import UserStats
from app.infrastructure.database.models.wiki_inventory import WikiPageModel, WikiSyncRunModel
from app.infrastructure.database.models.wiki_silver import WikiPageSilverModel

__all__ = [
    "ChannelModeCeilingModel",
    "CoreMemoryConsolidationModel",
    "CoreMemoryModel",
    "ThreadModel",
    "ThreadSummaryModel",
    "ThreadTurnModel",
    "AccountIdentityModel",
    "AccountModel",
    "AccountTokenModel",
    "AuthSessionModel",
    "Base",
    "AdminAuditEventModel",
    "RoleAssignmentModel",
    "AdminMfaFactorModel",
    "AdminRecoveryCodeModel",
    "AdminSessionModel",
    "AdminStepUpModel",
    "DurableBackgroundJobModel",
    "User",
    "Conversation",
    "Message",
    "MessageRole",
    "discord_interactions",
    "discord_users",
    "guild_clear_cutoffs",
    "guild_settings",
    "legacy_affection_logs",
    "legacy_emotional_states",
    "MemoryFactModel",
    "MemoryMetadata",
    "MemoryType",
    "UserPrivacyPreferenceModel",
    "PrivacyPolicyAuditModel",
    "EmotionState",
    "ErasureJobModel",
    "UserStats",
    "LoreParentModel",
    "WikiSyncStateModel",
    "WikiPageModel",
    "WikiSyncRunModel",
    "WikiPageSilverModel",
    "KbAliasModel",
    "KbEntityModel",
    "KbGlossaryModel",
    "KbLocationEdgeModel",
    "KbQuestModel",
    "ChunkStateModel",
    "CorpusReleaseModel",
    "CorpusReleaseAuditEventModel",
    "CorpusReleaseQualityReportModel",
    "PipelineJobModel",
    "PipelineEventModel",
    "IngestionMetricModel",
    "IngestionSourceAuditEventModel",
    "IngestionSourceModel",
    "EntityModel",
    "AliasModel",
    "EntityRelationshipModel",
]
