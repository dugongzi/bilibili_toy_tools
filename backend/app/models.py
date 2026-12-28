import uuid
from datetime import date, datetime, timezone

from sqlalchemy import BigInteger, Boolean, CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Index, Integer, JSON, String, Table, Text, Column, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow():
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Identity:
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class Versioned:
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)


class User(Identity, Base):
    __tablename__ = 'users'
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column(String(256))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class ProxyConfig(Base):
    __tablename__ = 'proxy_config'
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    scheduled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    interval_minutes: Mapped[int] = mapped_column(Integer, default=60, nullable=False)
    proxy_parallel: Mapped[int] = mapped_column(Integer, default=3, server_default='3', nullable=False)
    proxy_global_slots: Mapped[int] = mapped_column(Integer, default=12, server_default='12', nullable=False)
    yt_dlp_workers: Mapped[int] = mapped_column(Integer, default=3, server_default='3', nullable=False)
    measurement_concurrency: Mapped[int] = mapped_column(Integer, default=20, server_default='20', nullable=False)
    subscription_fetch_count: Mapped[int] = mapped_column(Integer, default=20, server_default='20', nullable=False)
    next_check: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_recovery: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_route: Mapped[str] = mapped_column(String(20), default='', server_default='', nullable=False)
    last_route_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (CheckConstraint('id = 1'), CheckConstraint('interval_minutes >= 5 AND interval_minutes <= 1440'),
                      CheckConstraint('proxy_parallel >= 1'),
                      CheckConstraint('proxy_global_slots >= 1'),
                      CheckConstraint('yt_dlp_workers >= 1'),
                      CheckConstraint('measurement_concurrency >= 1'),
                      CheckConstraint('subscription_fetch_count >= 1 AND subscription_fetch_count <= 20'))


class ProxyEndpoint(Identity, Base):
    __tablename__ = 'proxy_endpoints'
    fingerprint: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    manual: Mapped[bool] = mapped_column(Boolean, default=True, server_default='true', nullable=False)
    encrypted_url: Mapped[str] = mapped_column(Text, nullable=False)
    display: Mapped[str] = mapped_column(String(512), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default='unknown', nullable=False)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str] = mapped_column(Text, default='', nullable=False)
    rank_latency_ms: Mapped[int | None] = mapped_column(Integer)
    usage_count: Mapped[int] = mapped_column(Integer, default=0, server_default='0', nullable=False)
    consecutive_failures: Mapped[int] = mapped_column(Integer, default=0, server_default='0', nullable=False)
    last_request_ms: Mapped[int | None] = mapped_column(Integer)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ProxySubscription(Identity, Base):
    __tablename__ = 'proxy_subscriptions'
    encrypted_url: Mapped[str] = mapped_column(Text, nullable=False)
    url_fingerprint: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    display: Mapped[str] = mapped_column(String(512), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    interval_minutes: Mapped[int] = mapped_column(Integer, default=60, nullable=False)
    next_update: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_update: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_result: Mapped[str] = mapped_column(String(200), default='', nullable=False)
    lease_id: Mapped[uuid.UUID | None] = mapped_column()
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    progress_total: Mapped[int] = mapped_column(Integer, default=0, server_default='0', nullable=False)
    progress_done: Mapped[int] = mapped_column(Integer, default=0, server_default='0', nullable=False)
    progress_failed: Mapped[int] = mapped_column(Integer, default=0, server_default='0', nullable=False)
    __table_args__ = (CheckConstraint('interval_minutes >= 5 AND interval_minutes <= 10080'),)


proxy_subscription_endpoints = Table(
    'proxy_subscription_endpoints', Base.metadata,
    Column('subscription_id', ForeignKey('proxy_subscriptions.id', ondelete='CASCADE'), primary_key=True),
    Column('endpoint_id', ForeignKey('proxy_endpoints.id', ondelete='CASCADE'), primary_key=True),
)


class Acquisition(Base):
    __tablename__ = 'acquisition_daily'
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), primary_key=True)
    day: Mapped[date] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(100), primary_key=True)
    count: Mapped[int]
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class QwenConfig(Versioned, Base):
    __tablename__ = 'qwen_configs'
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), primary_key=True)
    config: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)


class Session(Base):
    __tablename__ = 'sessions'
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CreatorProfile:
    history_sync_limit: Mapped[int | None] = mapped_column(Integer)
    profile_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    videos_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    auto_sync_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    avatar_url: Mapped[str] = mapped_column(String(2048), default='')
    signature: Mapped[str] = mapped_column(Text, default='')
    archive_count: Mapped[int] = mapped_column(BigInteger, default=0)
    total_likes: Mapped[int] = mapped_column(BigInteger, default=0)
    official_role: Mapped[int] = mapped_column(Integer, default=0)
    official_title: Mapped[str] = mapped_column(Text, default='')
    official_description: Mapped[str] = mapped_column(Text, default='')
    official_type: Mapped[int] = mapped_column(Integer, default=-1)


work_creator_categories = Table(
    'work_creator_categories', Base.metadata,
    Column('creator_id', ForeignKey('work_creators.id', ondelete='CASCADE'), primary_key=True),
    Column('category_id', ForeignKey('work_creator_category_definitions.id', ondelete='CASCADE'), primary_key=True),
)
work_video_categories = Table(
    'work_video_categories', Base.metadata,
    Column('video_id', ForeignKey('work_videos.id', ondelete='CASCADE'), primary_key=True),
    Column('category_id', ForeignKey('work_video_category_definitions.id', ondelete='CASCADE'), primary_key=True),
)
benchmark_video_categories = Table(
    'benchmark_video_categories', Base.metadata,
    Column('video_id', ForeignKey('benchmark_videos.id', ondelete='CASCADE'), primary_key=True),
    Column('category_id', ForeignKey('benchmark_video_category_definitions.id', ondelete='CASCADE'), primary_key=True),
)


class WorkCreatorCategory(Identity, Versioned, Base):
    __tablename__ = 'work_creator_category_definitions'
    __table_args__ = (UniqueConstraint('user_id', 'name'),)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'), index=True)
    name: Mapped[str] = mapped_column(String(120))


class WorkVideoCategory(Identity, Versioned, Base):
    __tablename__ = 'work_video_category_definitions'
    __table_args__ = (UniqueConstraint('user_id', 'name'),)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'), index=True)
    name: Mapped[str] = mapped_column(String(120))


class BenchmarkVideoCategory(Identity, Versioned, Base):
    __tablename__ = 'benchmark_video_category_definitions'
    name: Mapped[str] = mapped_column(String(120), unique=True)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    updated_by: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))


class WorkCreator(Identity, Versioned, CreatorProfile, Base):
    __tablename__ = 'work_creators'
    toy_url: Mapped[str | None] = mapped_column(String(2048))
    __table_args__ = (UniqueConstraint('user_id', 'uid'), UniqueConstraint('id', 'user_id', name='uq_work_creators_id_user_id'), CheckConstraint('followers >= 0'))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'), index=True)
    uid: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(200))
    followers: Mapped[int] = mapped_column(default=0)
    categories: Mapped[list['WorkCreatorCategory']] = relationship(secondary=work_creator_categories, lazy='selectin')


class VideoProfile:
    metadata_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    auto_sync_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cover_url: Mapped[str] = mapped_column(String(2048), default='')
    description: Mapped[str] = mapped_column(Text, default='')
    duration: Mapped[int] = mapped_column(Integer, default=0)
    owner_uid: Mapped[str] = mapped_column(String(32), default='')
    owner_name: Mapped[str] = mapped_column(String(200), default='')
    owner_avatar_url: Mapped[str] = mapped_column(String(2048), default='')
    owner: Mapped[dict] = mapped_column(JSON, default=dict)
    danmaku: Mapped[int] = mapped_column(BigInteger, default=0)
    reply: Mapped[int] = mapped_column(BigInteger, default=0)
    favorite: Mapped[int] = mapped_column(BigInteger, default=0)
    coin: Mapped[int] = mapped_column(BigInteger, default=0)
    share: Mapped[int] = mapped_column(BigInteger, default=0)
    stat: Mapped[dict] = mapped_column(JSON, default=dict)


class WorkVideo(Identity, Versioned, VideoProfile, Base):
    __tablename__ = 'work_videos'
    matrix_group_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey('matrix_groups.id', ondelete='SET NULL'), index=True)
    original_tasks: Mapped[list | None] = mapped_column(JSON)
    __table_args__ = (
        UniqueConstraint('user_id', 'bvid'),
        ForeignKeyConstraint(('creator_id', 'user_id'), ('work_creators.id', 'work_creators.user_id'), ondelete='CASCADE', name='fk_work_videos_creator_owner'),
        CheckConstraint('views >= 0'),
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'), index=True)
    creator_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('work_creators.id', ondelete='CASCADE'), index=True)
    bvid: Mapped[str] = mapped_column(String(12))
    title: Mapped[str] = mapped_column(String(500))
    category: Mapped[str] = mapped_column(String(120), default='未分类')
    views: Mapped[int] = mapped_column(default=0)
    likes: Mapped[int] = mapped_column(default=0)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    categories: Mapped[list['WorkVideoCategory']] = relationship(secondary=work_video_categories, lazy='selectin')


class MatrixGroup(Identity, Versioned, Base):
    __tablename__ = 'matrix_groups'
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), index=True)
    name: Mapped[str] = mapped_column(String(200))
    tasks: Mapped[list] = mapped_column(JSON, default=list)


class VideoTask(Identity, Versioned, Base):
    __tablename__ = 'video_tasks'
    __table_args__ = (CheckConstraint("kind IN ('qwen_office', 'cloud_drive')"), CheckConstraint('position >= 0'))
    video_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('work_videos.id', ondelete='CASCADE'), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(String(200))
    skip_triple_check: Mapped[bool] = mapped_column(Boolean, default=False, server_default='false')
    intro: Mapped[str] = mapped_column(String(2000), default='')
    instruction: Mapped[str] = mapped_column(String(20000), default='')
    skill_name: Mapped[str] = mapped_column(String(200), default='')
    skill_description: Mapped[str] = mapped_column(String(2000), default='')
    description: Mapped[str] = mapped_column(String(4000), default='')
    position: Mapped[int] = mapped_column(default=0)
    links: Mapped[list['TaskLink']] = relationship(cascade='all, delete-orphan', lazy='selectin', order_by='TaskLink.position')


class SkillLink(Base):
    __tablename__ = 'skill_links'
    __table_args__ = (CheckConstraint('position >= 0'),)
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    video_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('work_videos.id', ondelete='CASCADE'), index=True)
    position: Mapped[int] = mapped_column(Integer)
    task_digest: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[int] = mapped_column(BigInteger, index=True)
    analytics_allowed: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    analytics_context: Mapped[dict] = mapped_column(JSON, default=dict, server_default='{}', nullable=False)


class StandaloneSkill(Identity, Base):
    __tablename__ = 'standalone_skills'
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), index=True)
    token: Mapped[str] = mapped_column(String(43), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(String(2000), default='')
    instruction: Mapped[str] = mapped_column(Text)
    expires_at: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    read_count: Mapped[int] = mapped_column(BigInteger, default=0, server_default='0')
    last_read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ResourceEntry(Base):
    __tablename__ = 'resource_entries'
    __table_args__ = (UniqueConstraint('video_id'),)
    code: Mapped[str] = mapped_column(String(16), primary_key=True)
    video_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('work_videos.id', ondelete='CASCADE'), index=True)


class ResourcePhrase(Base):
    __tablename__ = 'resource_phrases'
    code: Mapped[str] = mapped_column(String(24), primary_key=True)
    video_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('work_videos.id', ondelete='CASCADE'), unique=True)
    encrypted_url: Mapped[str] = mapped_column(Text, nullable=False)


class TaskLink(Base):
    __tablename__ = 'task_links'
    __table_args__ = (CheckConstraint('position >= 0'),)
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    task_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('video_tasks.id', ondelete='CASCADE'), index=True)
    label: Mapped[str] = mapped_column(String(200))
    url: Mapped[str] = mapped_column(String(2048))
    code: Mapped[str] = mapped_column(String(200), default='')
    position: Mapped[int] = mapped_column(default=0)


benchmark_creator_categories = Table(
    'benchmark_creator_categories', Base.metadata,
    Column('creator_id', ForeignKey('benchmark_creators.id', ondelete='CASCADE'), primary_key=True),
    Column('category_id', ForeignKey('benchmark_categories.id', ondelete='CASCADE'), primary_key=True),
)


class BenchmarkCreator(Identity, Versioned, CreatorProfile, Base):
    __tablename__ = 'benchmark_creators'
    __table_args__ = (CheckConstraint('followers >= 0'),)
    uid: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    followers: Mapped[int] = mapped_column(default=0)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'), index=True)
    created_by_name: Mapped[str] = mapped_column(String(120))
    updated_by: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    updated_by_name: Mapped[str] = mapped_column(String(120))
    categories: Mapped[list['BenchmarkCategory']] = relationship(secondary=benchmark_creator_categories, lazy='selectin')


class AutoSyncConfig(Base):
    __tablename__ = 'auto_sync_config'
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    account_interval_hours: Mapped[int] = mapped_column(Integer, default=12, nullable=False)
    video_interval_hours: Mapped[int] = mapped_column(Integer, default=24, nullable=False)
    spacing_seconds: Mapped[int] = mapped_column(Integer, default=60, nullable=False)
    latest_limit: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    existing_limit: Mapped[int] = mapped_column(Integer, default=10, nullable=False)
    generation: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    next_run: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lease_id: Mapped[uuid.UUID | None] = mapped_column()
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (CheckConstraint('id = 1'),)


class AutoSyncRun(Identity, Base):
    __tablename__ = 'auto_sync_runs'
    space: Mapped[str] = mapped_column(String(20), nullable=False)
    creator_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    creator_uid: Mapped[str] = mapped_column(String(32), nullable=False)
    creator_name: Mapped[str] = mapped_column(String(200), nullable=False)
    owner_id: Mapped[uuid.UUID | None] = mapped_column()
    owner_name: Mapped[str | None] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    details: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)


class AutoSyncCycle(Identity, Base):
    __tablename__ = 'auto_sync_cycles'
    status: Mapped[str] = mapped_column(String(20), default='running', nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AutoSyncTask(Identity, Base):
    __tablename__ = 'auto_sync_tasks'
    cycle_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('auto_sync_cycles.id', ondelete='CASCADE'), index=True)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    space: Mapped[str] = mapped_column(String(20), nullable=False)
    creator_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    creator_uid: Mapped[str] = mapped_column(String(32), nullable=False)
    creator_name: Mapped[str] = mapped_column(String(200), nullable=False)
    owner_id: Mapped[uuid.UUID | None] = mapped_column()
    owner_name: Mapped[str | None] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(20), default='pending', nullable=False)
    run_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    details: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (UniqueConstraint('cycle_id', 'position'),)


class ManualSyncTask(Identity, Base):
    __tablename__ = 'manual_sync_tasks'
    space: Mapped[str] = mapped_column(String(20), nullable=False)
    creator_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    creator_uid: Mapped[str] = mapped_column(String(32), nullable=False)
    creator_name: Mapped[str] = mapped_column(String(200), nullable=False)
    owner_id: Mapped[uuid.UUID | None] = mapped_column()
    owner_name: Mapped[str | None] = mapped_column(String(120))
    requested_by: Mapped[uuid.UUID] = mapped_column(nullable=False)
    requested_by_name: Mapped[str] = mapped_column(String(120), nullable=False)
    scope: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default='pending', nullable=False)
    run_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    details: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (Index('ix_manual_sync_tasks_status_created_at', 'status', 'created_at'),)


class AnalyticsEvent(Base):
    __tablename__ = 'analytics_events'
    event_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    video_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('work_videos.id', ondelete='CASCADE'), index=True)
    event: Mapped[str] = mapped_column(String(40))
    visitor_hash: Mapped[str] = mapped_column(String(64))
    device: Mapped[str] = mapped_column(String(10))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    scheme_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    placement: Mapped[str | None] = mapped_column(String(10), nullable=True)
    recommendation_token: Mapped[str | None] = mapped_column(String(64), nullable=True)
    rule: Mapped[str | None] = mapped_column(String(20), nullable=True)
    source: Mapped[str] = mapped_column(String(16), default='production', server_default='production')
    claim_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    task_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    reason: Mapped[str | None] = mapped_column(String(40), nullable=True)
    snapshot: Mapped[dict] = mapped_column(JSON, default=dict, server_default='{}', nullable=False)
    __table_args__ = (Index('ix_analytics_events_video_time_id', 'video_id', 'created_at', 'event_id'),)


class RecommendationBatch(Base):
    __tablename__ = 'recommendation_batches'
    token: Mapped[str] = mapped_column(String(64), primary_key=True)
    creator_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('work_creators.id', ondelete='CASCADE'))
    scheme_id: Mapped[uuid.UUID] = mapped_column()
    placement: Mapped[str] = mapped_column(String(10))
    candidates: Mapped[dict] = mapped_column(JSON)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class AnalyticsDaily(Base):
    __tablename__ = 'analytics_daily'
    video_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('work_videos.id', ondelete='CASCADE'), primary_key=True)
    day: Mapped[str] = mapped_column(String(10), primary_key=True)
    event: Mapped[str] = mapped_column(String(40), primary_key=True)
    dimension: Mapped[str] = mapped_column(String(100), primary_key=True)
    source: Mapped[str] = mapped_column(String(16), primary_key=True, default='production', server_default='production')
    count: Mapped[int] = mapped_column(Integer, default=0)
    visitors: Mapped[int] = mapped_column(Integer, default=0)


class AnalyticsDailyVisitor(Base):
    __tablename__ = 'analytics_daily_visitors'
    video_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('work_videos.id', ondelete='CASCADE'), primary_key=True)
    day: Mapped[str] = mapped_column(String(10), primary_key=True)
    event: Mapped[str] = mapped_column(String(40), primary_key=True)
    dimension: Mapped[str] = mapped_column(String(100), primary_key=True)
    visitor_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    source: Mapped[str] = mapped_column(String(16), primary_key=True, default='production', server_default='production')


class AnalyticsMaintenance(Base):
    __tablename__ = 'analytics_maintenance'
    name: Mapped[str] = mapped_column(String(30), primary_key=True)
    next_run: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class TripleCredit(Base):
    __tablename__ = 'triple_credits'
    creator_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('work_creators.id', ondelete='CASCADE'), primary_key=True)
    identity_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    video_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('work_videos.id', ondelete='CASCADE'), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class RecommendationScheme(Identity, Versioned, Base):
    __tablename__ = 'recommendation_schemes'
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), index=True)
    name: Mapped[str] = mapped_column(String(200))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    allow_cross_creator: Mapped[bool] = mapped_column(Boolean, default=False, server_default='false')
    creator_ids: Mapped[list] = mapped_column(JSON)
    count: Mapped[int] = mapped_column(Integer)
    rules: Mapped[list] = mapped_column(JSON)


class BenchmarkCategory(Identity, Versioned, Base):
    __tablename__ = 'benchmark_categories'
    name: Mapped[str] = mapped_column(String(120), unique=True)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))
    updated_by: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'))


class BenchmarkVideo(Identity, Versioned, VideoProfile, Base):
    __tablename__ = 'benchmark_videos'
    __table_args__ = (CheckConstraint('views >= 0'), CheckConstraint('likes >= 0'))
    creator_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('benchmark_creators.id', ondelete='CASCADE'), index=True)
    categories: Mapped[list['BenchmarkVideoCategory']] = relationship(secondary=benchmark_video_categories, lazy='selectin')
    bvid: Mapped[str] = mapped_column(String(12), unique=True)
    title: Mapped[str] = mapped_column(String(500))
    category: Mapped[str] = mapped_column(String(120), default='未分类')
    views: Mapped[int] = mapped_column(default=0)
    likes: Mapped[int] = mapped_column(default=0)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
