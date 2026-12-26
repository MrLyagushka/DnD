"""SQLAlchemy models: users, characters, campaigns, messages and world facts."""

from datetime import datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base


class User(Base):
    """A Telegram user of the game."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    tg_id: Mapped[int] = mapped_column(BigInteger, unique=True, index=True)
    username: Mapped[str | None] = mapped_column(String(64), default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Character(Base):
    """A player character of the demo system (one per game slot)."""

    __tablename__ = "characters"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    campaign_id: Mapped[int] = mapped_column(ForeignKey("campaigns.id"), index=True)
    user_id: Mapped[int | None] = mapped_column(Integer, default=None)
    name: Mapped[str] = mapped_column(String(40))
    archetype: Mapped[str] = mapped_column(String(20))
    backstory: Mapped[str] = mapped_column(Text, default="")
    difficulty: Mapped[str] = mapped_column(String(10), default="normal")
    stats: Mapped[dict] = mapped_column(JSON)
    hp: Mapped[int] = mapped_column(Integer)
    max_hp: Mapped[int] = mapped_column(Integer)
    level: Mapped[int] = mapped_column(Integer, default=1)
    xp: Mapped[int] = mapped_column(Integer, default=0)
    abilities: Mapped[list] = mapped_column(JSON)
    inventory: Mapped[list] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Campaign(Base):
    """A game slot: one campaign per slot, several slots per user; system = demo | 5e."""

    __tablename__ = "campaigns"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    name: Mapped[str] = mapped_column(String(60), default="Кампания")
    system: Mapped[str] = mapped_column(String(10), default="demo", server_default="demo")
    story: Mapped[str] = mapped_column(Text, default="", server_default="")
    dm_secret: Mapped[str] = mapped_column(Text, default="", server_default="")
    hardcore: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")  # смерть окончательна
    dead: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")  # мир окончен, только чтение
    invite_code: Mapped[str | None] = mapped_column(String(16), default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class CampaignMember(Base):
    """A guest of a shared campaign (the owner is campaigns.user_id)."""

    __tablename__ = "campaign_members"
    __table_args__ = (UniqueConstraint("campaign_id", "user_id"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    campaign_id: Mapped[int] = mapped_column(ForeignKey("campaigns.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)


class Character5e(Base):
    """5e state of a character: skill/save proficiencies, hit dice, spell slots, pending ASI."""

    __tablename__ = "characters_5e"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    character_id: Mapped[int] = mapped_column(ForeignKey("characters.id"), unique=True, index=True)
    state: Mapped[dict] = mapped_column(JSON)


class UserSettings(Base):
    """Per-user preferences: active game slot and TTS voice/speed (NULL = server defaults)."""

    __tablename__ = "user_settings"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), unique=True, index=True)
    active_campaign_id: Mapped[int | None] = mapped_column(Integer, default=None)
    tts_voice: Mapped[str | None] = mapped_column(String(32), default=None)
    tts_speed: Mapped[float | None] = mapped_column(Float, default=None)


class Message(Base):
    """A chat message; full history is kept forever, cards hold mechanics results."""

    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    campaign_id: Mapped[int] = mapped_column(ForeignKey("campaigns.id"), index=True)
    role: Mapped[str] = mapped_column(String(10))
    content: Mapped[str] = mapped_column(Text)
    cards: Mapped[list] = mapped_column(JSON, default=list)
    author: Mapped[str | None] = mapped_column(String(40), default=None)
    speech: Mapped[list | None] = mapped_column(JSON, default=list)  # реплики NPC: speaker/gender/voice/line
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class SceneSummary(Base):
    """Compressed memory: level 0 = scene chunk, level 1 = arc (summary of scenes)."""

    __tablename__ = "scene_summaries"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    campaign_id: Mapped[int] = mapped_column(ForeignKey("campaigns.id"), index=True)
    level: Mapped[int] = mapped_column(Integer, default=0)
    from_message_id: Mapped[int] = mapped_column(Integer)
    to_message_id: Mapped[int] = mapped_column(Integer)
    summary: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class AudioCache(Base):
    """TTS cache metadata; mp3 bytes live under data_dir/audio/<hash>.mp3."""

    __tablename__ = "audio_cache"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    voice: Mapped[str] = mapped_column(String(64))
    chars: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Combat(Base):
    """Active combat of a campaign: engine-side enemy state + character snapshot for death rollback."""

    __tablename__ = "combats"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    campaign_id: Mapped[int] = mapped_column(ForeignKey("campaigns.id"), unique=True, index=True)
    state: Mapped[dict] = mapped_column(JSON)
    snapshot: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Donation(Base):
    """A Telegram Stars payment; charge_id makes webhook replays idempotent."""

    __tablename__ = "donations"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    tg_id: Mapped[int] = mapped_column(BigInteger, index=True)
    amount: Mapped[int] = mapped_column(Integer)
    charge_id: Mapped[str] = mapped_column(String(128), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class UsageEvent(Base):
    """Per-user spend counters: turn / tts_chars / stt, aggregated monthly."""

    __tablename__ = "usage_events"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    kind: Mapped[str] = mapped_column(String(16))
    amount: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), index=True)


class WorldFact(Base):
    """A structured world-journal entry maintained by the narrator via tools."""

    __tablename__ = "world_facts"
    __table_args__ = (UniqueConstraint("campaign_id", "key"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    campaign_id: Mapped[int] = mapped_column(ForeignKey("campaigns.id"), index=True)
    key: Mapped[str] = mapped_column(String(64))
    fact: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(10), default="active", server_default="active")  # для целей и квестов
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


class NpcVoice(Base):
    """TTS voice pinned to an NPC for the whole campaign."""

    __tablename__ = "npc_voices"
    __table_args__ = (UniqueConstraint("campaign_id", "name"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    campaign_id: Mapped[int] = mapped_column(ForeignKey("campaigns.id"), index=True)
    name: Mapped[str] = mapped_column(String(40))
    voice: Mapped[str] = mapped_column(String(32))


class Npc(Base):
    """Sheet of a non-player character: numbers are owned by code."""

    __tablename__ = "npcs"
    __table_args__ = (UniqueConstraint("campaign_id", "key"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    campaign_id: Mapped[int] = mapped_column(ForeignKey("campaigns.id"), index=True)
    key: Mapped[str] = mapped_column(String(40))
    data: Mapped[dict] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
