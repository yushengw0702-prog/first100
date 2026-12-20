from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class CommentRecord(BaseModel):
    model_config = ConfigDict(extra="ignore")

    comment_id: str
    row_index: int
    user_id: str | None
    nickname: str | None
    content: str
    comment_time_raw: str | None = None
    source_url: str | None = None
    ip_location: str | None = None
    comment_date: str | None = None
    days_ago: int | None = None
    freshness: int | None = None


class IntentItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    comment_id: str
    has_specific_pain: bool
    has_help_ask: bool
    agree_only: bool
    intent_score: int = Field(ge=0, le=100)
    pain_quote: str
    # 购买意愿通道（独立于痛点+求助）：纯购买评论（如“怎么买/求链接”）靠此进主池。
    # 默认 0/"" 保证旧批次数据与旧判定结果向后兼容。
    purchase_intent_score: int = Field(default=0, ge=0, le=100)
    purchase_quote: str = ""


class IntentBatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    results: list[IntentItem]


class RealSignalItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    comment_id: str
    promo: bool
    promo_quote: str
    shill: bool
    shill_quote: str
    personal_detail: bool
    personal_detail_quote: str
    context_continuation: bool
    context_continuation_quote: str
    natural_speech: bool
    natural_quote: str


class RealSignalBatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    results: list[RealSignalItem]


class ProfileItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    profile_id: str
    gender: Literal["男", "女", "未知"]
    gender_quote: str
    age_group: str
    age_quote: str
    occupation: str
    occupation_quote: str


class ProfileBatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    results: list[ProfileItem]


class DraftItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    draft_id: str
    message: str = Field(min_length=1, max_length=240)
    reference_quote: str
    why: str


class DraftBatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    results: list[DraftItem]
