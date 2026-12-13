import uuid
from datetime import datetime, timezone

from sqlalchemy import BigInteger, Boolean, CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Integer, JSON, String, Table, Text, Column, UniqueConstraint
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
    __table_args__ = (UniqueConstraint('user_id', 'uid'), UniqueConstraint('id', 'user_id', name='uq_work_creators_id_user_id'), CheckConstraint('followers >= 0'))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('users.id'), index=True)
    uid: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(200))
    followers: Mapped[int] = mapped_column(default=0)
    categories: Mapped[list['WorkCreatorCategory']] = relationship(secondary=work_creator_categories, lazy='selectin')


class VideoProfile:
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


class VideoTask(Identity, Versioned, Base):
    __tablename__ = 'video_tasks'
    __table_args__ = (CheckConstraint("kind IN ('qwen_office', 'cloud_drive')"), CheckConstraint('position >= 0'))
    video_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('work_videos.id', ondelete='CASCADE'), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(String(200))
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


class ResourceEntry(Base):
    __tablename__ = 'resource_entries'
    code: Mapped[str] = mapped_column(String(16), primary_key=True)
    video_id: Mapped[uuid.UUID] = mapped_column(ForeignKey('work_videos.id', ondelete='CASCADE'), unique=True, index=True)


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
