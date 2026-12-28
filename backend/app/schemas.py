import re
import unicodedata
from datetime import datetime, timezone
from typing import Annotated, Any, Literal
from uuid import UUID
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Name = Annotated[str, Field(min_length=1, max_length=200)]
Count = Annotated[int, Field(ge=0, le=2147483647)]


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class RuntimeLogConfigInput(Input):
    detailed_logging: bool = Field(strict=True)


class QwenConfigInput(Input):
    enabled: bool = False
    banner_enabled: bool = False
    two_step_unlock: bool = False
    brand_name: str = Field(default='千问', max_length=200)
    download_url: str = Field(default='', max_length=2048)
    download_url_macos: str = Field(default='', max_length=2048)
    h5_url: str = Field(default='', max_length=2048)
    official_url: str = Field(default='', max_length=2048)
    toy_short_url: str = Field(default='', max_length=2048)
    wps_share_id: str = Field(default='', max_length=2048)
    acquisition_auto_sync: bool = Field(default=True, strict=True)
    acquisition_sync_minutes: int = Field(default=360, ge=5, le=10080, strict=True)
    banner_headline: str = Field(default='千问 AI 办公', max_length=200)
    banner_title: str = Field(default='让 AI 帮你高效办公', max_length=200)
    banner_desc: str = Field(default='体验千问，开启智能办公', max_length=2000)
    banner_tag: str = Field(default='AI 办公', max_length=200)
    banner_pill1: str = Field(default='智能创作', max_length=200)
    banner_pill2: str = Field(default='高效办公', max_length=200)
    banner_foot: str = Field(default='千问助力每一份灵感', max_length=500)
    banner_btn: str = Field(default='立即体验', max_length=200)
    modal_title: str = Field(default='体验千问，获取提示词', max_length=200)
    modal_sub: str = Field(default='点击下载后即可获取提示词', max_length=2000)
    perk1_top: str = Field(default='智能写作', max_length=200)
    perk1_bot: str = Field(default='轻松生成优质内容', max_length=500)
    perk2_top: str = Field(default='高效办公', max_length=200)
    perk2_bot: str = Field(default='让工作更简单', max_length=500)
    perk3_top: str = Field(default='灵感助手', max_length=200)
    perk3_bot: str = Field(default='随时开启创作', max_length=500)
    modal_btn: str = Field(default='下载并获取提示词', max_length=200)
    os_text: str = Field(default='请选择适合你设备的版本', max_length=500)

    @field_validator('download_url', 'download_url_macos', 'h5_url', 'official_url', 'toy_short_url')
    @classmethod
    def safe_url(cls, value):
        if not value:
            return value
        if any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in value) or '\\' in value:
            raise ValueError('链接必须是 HTTP(S) 地址')
        parsed = urlsplit(value)
        if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username is not None or parsed.password is not None:
            raise ValueError('链接必须是 HTTP(S) 地址')
        parsed.port
        return value

    @field_validator('wps_share_id')
    @classmethod
    def wps_share_id_code(cls, value):
        if not value:
            return ''
        code = value
        if '://' in value:
            parts = [part for part in urlsplit(value).path.split('/') if part]
            code = parts[-1] if parts else ''
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', code):
            raise ValueError('快查表单请填写 shareId 或快查页面链接')
        return code


class QwenConfigUpdate(QwenConfigInput):
    version: int = Field(ge=1)


class Login(Input):
    email: str = Field(min_length=3, max_length=254, pattern=r'^[^\s@]+@[^\s@]+\.[^\s@]+$')
    password: str = Field(min_length=1, max_length=1024)
    remember: bool = False

    @field_validator('email')
    @classmethod
    def normalize_email(cls, value):
        return value.casefold()

    @field_validator('password', mode='before')
    @classmethod
    def preserve_password(cls, value):
        return value

    model_config = ConfigDict(extra='forbid', str_strip_whitespace=False)


class UserInput(Input):
    name: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=254, pattern=r'^[^\s@]+@[^\s@]+\.[^\s@]+$')
    password: str = Field(min_length=1, max_length=1024)
    enabled: bool = True

    @field_validator('password', mode='before')
    @classmethod
    def preserve_password(cls, value):
        return value

    model_config = ConfigDict(extra='forbid', str_strip_whitespace=False)

    @field_validator('email')
    @classmethod
    def normalize_email(cls, value):
        return value.casefold()


class UserUpdate(Input):
    name: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=254, pattern=r'^[^\s@]+@[^\s@]+\.[^\s@]+$')
    enabled: bool
    password: str | None = Field(default=None, min_length=1, max_length=1024)
    updated_at: datetime

    @field_validator('password', mode='before')
    @classmethod
    def preserve_password(cls, value):
        return value

    model_config = ConfigDict(extra='forbid', str_strip_whitespace=False)

    @field_validator('email')
    @classmethod
    def normalize_email(cls, value):
        return value.casefold()


class VideoLinkImport(Input):
    input: str = Field(min_length=1, max_length=2048)


class CreatorInput(Input):
    uid: str = Field(pattern=r'^[0-9]{1,32}$')
    name: Name
    followers: Count = 0
    avatar_url: str = Field(default='', max_length=2048)
    signature: str = ''
    archive_count: int = Field(default=0, ge=0, le=9223372036854775807)
    total_likes: int = Field(default=0, ge=0, le=9223372036854775807)
    official_role: int = Field(default=0, ge=0, le=2147483647)
    official_title: str = ''
    official_description: str = ''
    official_type: int = Field(default=-1, ge=-1, le=2147483647)
    category_ids: list[UUID] = Field(default_factory=list, max_length=100)

    @field_validator('uid')
    @classmethod
    def normalize_uid(cls, value):
        normalized = value.lstrip('0') or '0'
        if normalized == '0':
            raise ValueError('UID 必须大于零')
        return normalized


class MatrixCreate(Input):
    name: Name
    source_video_id: UUID
    video_versions: dict[UUID, int] = Field(min_length=1, max_length=1000)


class MatrixMembers(Input):
    version: int = Field(ge=1, strict=True)
    video_versions: dict[UUID, int] = Field(min_length=1, max_length=1000)


class CreatorRefresh(Input):
    version: int = Field(ge=1, strict=True)


class CreatorImport(Input):
    uid: str = Field(min_length=1, max_length=2048)

    @field_validator('uid')
    @classmethod
    def normalize_uid(cls, value):
        return value.strip()


class VideoImport(Input):
    creator_id: UUID
    bvid: str = Field(pattern=r'^BV[a-zA-Z0-9]{10}$')


class BenchmarkVideoBatchImport(Input):
    inputs: list[str] = Field(min_length=1, max_length=100)

    @field_validator('inputs')
    @classmethod
    def validate_inputs(cls, values):
        cleaned = [value.strip() for value in values]
        if any(not value or len(value) > 2048 for value in cleaned):
            raise ValueError('每条视频链接或 BV 号必须有效。')
        return list(dict.fromkeys(cleaned))


class CreatorUpdate(Input):
    toy_url: str | None = Field(default=None, max_length=2048)

    @field_validator('toy_url')
    @classmethod
    def validate_toy_url(cls, value):
        if not value:
            return None
        from urllib.parse import parse_qs
        parsed = urlsplit(value)
        if (not parsed.hostname or parsed.username is not None or parsed.password is not None
                or '\\' in value or '#' in value or any(c.isspace() or ord(c) < 32 for c in value)
                or 'entry' in parse_qs(parsed.query, keep_blank_values=True)):
            raise ValueError('请填写不带凭据、片段或 entry 参数的 Toy 入口地址')
        parsed.port
        if parsed.scheme != 'https' and not (parsed.scheme == 'http' and parsed.hostname in ('localhost', '127.0.0.1', '::1')):
            raise ValueError('公网 Toy 地址必须使用 HTTPS')
        return value

    version: int = Field(ge=1)
    name: Name
    followers: Count = 0
    category_ids: list[UUID] = Field(default_factory=list, max_length=100)


class CategoryInput(Input):
    name: str = Field(min_length=1, max_length=120)

    @field_validator('name')
    @classmethod
    def normalize_name(cls, value):
        value = unicodedata.normalize('NFKC', value).strip().casefold()
        if not value or len(value) > 120:
            raise ValueError('分类名称无效')
        return value


class CategoryUpdate(CategoryInput):
    version: int = Field(ge=1)


class VideoInput(Input):
    category_ids: list[UUID] = Field(default_factory=list, max_length=100)
    creator_id: UUID
    bvid: str = Field(pattern=r'^BV[a-zA-Z0-9]{10}$')
    title: Annotated[str, Field(min_length=1, max_length=500)]
    category: str = Field(default='未分类', min_length=1, max_length=120)
    views: Count = 0
    likes: Count = 0
    published_at: datetime
    cover_url: str = Field(default='', max_length=2048)
    description: str = ''
    duration: int = Field(default=0, ge=0, le=2147483647)
    owner_uid: str = Field(default='', max_length=32, pattern=r'^[0-9]*$')
    owner_name: str = Field(default='', max_length=200)
    owner_avatar_url: str = Field(default='', max_length=2048)
    owner: dict[str, Any] = Field(default_factory=dict)
    danmaku: int = Field(default=0, ge=0, le=9223372036854775807)
    reply: int = Field(default=0, ge=0, le=9223372036854775807)
    favorite: int = Field(default=0, ge=0, le=9223372036854775807)
    coin: int = Field(default=0, ge=0, le=9223372036854775807)
    share: int = Field(default=0, ge=0, le=9223372036854775807)
    stat: dict[str, Any] = Field(default_factory=dict)

    @field_validator('published_at')
    @classmethod
    def timezone_required(cls, value):
        if value.tzinfo is None:
            raise ValueError('发布时间必须包含时区')
        return value.astimezone(timezone.utc)


class VideoUpdate(VideoInput):
    version: int = Field(ge=1)
    creator_id: UUID = Field(default=None)
    bvid: str = Field(default=None, pattern=r'^BV[a-zA-Z0-9]{10}$')
    published_at: datetime = Field(default=None)


class LinkInput(Input):
    label: Name
    url: str = Field(max_length=2048)
    code: str = Field(default='', max_length=200)
    position: int = Field(default=0, ge=0)

    @field_validator('url')
    @classmethod
    def safe_url(cls, value):
        parsed = urlsplit(value)
        if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError('链接必须是 HTTP(S) 地址')
        return value


class TaskInput(Input):
    kind: Literal['qwen_office', 'cloud_drive']
    title: Name
    skip_triple_check: bool = False
    intro: str = Field(default='', max_length=2000)
    instruction: str = Field(default='', max_length=20000)
    skill_name: str = Field(default='', max_length=200)
    skill_description: str = Field(default='', max_length=2000)
    description: str = Field(default='', max_length=4000)
    position: int = Field(default=0, ge=0)
    links: list[LinkInput] = Field(default_factory=list, max_length=100)


class TaskUpdate(TaskInput):
    version: int = Field(ge=1)


class DebugClaim(Input):
    unlock_token: str = Field(default='', max_length=512, repr=False)
    visitor_id: UUID | None = None
    event_id: UUID | None = None
    device: Literal['pc', 'mobile'] = 'pc'


class PublicClaim(Input):
    unlock_token: str = Field(default='', max_length=512, repr=False)
    channel: str | None = Field(default=None, max_length=64, pattern=r'^[A-Za-z0-9_.-]{1,64}$')
    recommendation_token: str | None = Field(default=None, max_length=4096)
    scheme_id: UUID | None = None
    placement: Literal['library', 'claim'] | None = None
    recommendation_click_id: UUID | None = None
    visitor_id: UUID | None = None
    event_id: UUID | None = None
    device: Literal['pc', 'mobile'] = 'pc'
    toy_open_id: str | None = Field(default=None, max_length=256)
    is_author: bool = False
    uid: str = Field(pattern=r'^[1-9][0-9]{0,31}$')
    bvid: str = Field(pattern=r'^BV[a-zA-Z0-9]{10}$')
    followed: bool = Field(strict=True)
    liked: bool = Field(strict=True)
    coined: bool = Field(strict=True)
    favorited: bool = Field(strict=True)

    @property
    def triple_completed(self) -> bool:
        return self.liked and self.coined and self.favorited


class DownloadClick(Input):
    claim_token: str = Field(min_length=1, max_length=20000)


class PublicEvent(Input):
    channel: str | None = Field(default=None, max_length=64, pattern=r'^[A-Za-z0-9_.-]{1,64}$')
    event: Literal['page_view', 'video_view', 'claim_failed', 'claim_received', 'claim_open', 'eligibility_pass', 'download_click', 'prompt_copy', 'recommendation_impression', 'recommendation_click']
    visitor_id: UUID
    event_id: UUID
    device: Literal['pc', 'mobile']
    scheme_id: UUID | None = None
    placement: Literal['library', 'claim'] | None = None
    recommendation_token: str | None = Field(default=None, max_length=4096)
    task_id: UUID | None = None
    claim_id: UUID | None = None
    reason: Literal['not_logged_in', 'user_denied', 'requirements_unmet', 'sdk_error', 'request_failed'] | None = None


class RecommendationItem(Input):
    video_id: UUID
    weight: int = Field(ge=1, le=100, strict=True)


class RecommendationRule(Input):
    kind: Literal['latest', 'hot', 'selected']
    probability: int = Field(default=0, ge=0, le=100, strict=True)
    quota: int | None = Field(default=None, ge=0, le=12, strict=True)
    limit: int = Field(ge=1, le=100, strict=True)
    days: Literal[1, 3, 7, 30, 90]
    items: list[RecommendationItem] = Field(default_factory=list, max_length=100)


class RecommendationInput(Input):
    name: Name
    enabled: bool
    allow_cross_creator: bool = False
    creator_ids: list[UUID] = Field(min_length=1, max_length=100)
    count: int = Field(ge=1, le=12, strict=True)
    rules: list[RecommendationRule] = Field(min_length=1, max_length=100)

    @model_validator(mode='after')
    def valid_probabilities(self):
        quotas = [rule.quota for rule in self.rules]
        if any(quota is not None for quota in quotas):
            if any(quota is None for quota in quotas) or sum(quotas) != self.count:
                raise ValueError('每条规则必须设置固定名额，名额合计必须等于推荐数量')
        elif sum(rule.probability for rule in self.rules) != 100:
            raise ValueError('规则概率之和必须为100')
        if len(set(self.creator_ids)) != len(self.creator_ids):
            raise ValueError('作者不可重复')
        for rule in self.rules:
            if len({item.video_id for item in rule.items}) != len(rule.items):
                raise ValueError('指定视频不可重复')
        return self


class RecommendationUpdate(RecommendationInput):
    version: int = Field(ge=1)


class BatchPreview(Input):
    text: str = Field(max_length=30000)


class BatchImport(Input):
    bvids: list[Annotated[str, Field(pattern=r'^BV[a-zA-Z0-9]{10}$')]] = Field(max_length=100)


class TaskCollection(Input):
    version: int = Field(ge=1)
    tasks: list[TaskInput] = Field(max_length=100)
    task_versions: dict[UUID, int] = Field(default_factory=dict)
