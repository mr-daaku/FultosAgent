"""Link and voice settings shared by the runtime and local controls."""

from __future__ import annotations

from ipaddress import IPv4Address
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class LinkScreenCfg(BaseModel):
    fps: int = Field(8, ge=1, le=20)
    quality: int = Field(55, ge=20, le=85)
    max_w: int = Field(1280, ge=320, le=1920)
    monitor: int = Field(0, ge=0, le=64)


class LinkCfg(BaseModel):
    enabled: bool = False
    bind: str = ""
    port: int = Field(8766, ge=1, le=65535)
    key_mode: Literal["per_start", "persistent"] = "per_start"
    allow_confirm_from_phone: Literal[False] = False
    allow_remote_shutdown: Literal[False] = False
    mirror_to_telegram: bool = False
    screen: LinkScreenCfg = Field(default_factory=LinkScreenCfg)

    @field_validator("bind")
    @classmethod
    def valid_address(cls, value: str) -> str:
        return str(IPv4Address(value)) if value else ""


class SttCfg(BaseModel):
    provider: Literal["auto", "local", "cloud"] = "auto"
    language: Literal["auto", "hi", "en"] = "auto"


class TtsCfg(BaseModel):
    progress: bool = True
    language: Literal["auto", "hi", "en", "hinglish"] = "auto"
    gender: Literal["auto", "female", "male"] = "auto"


class VoiceCfg(BaseModel):
    stt: SttCfg = Field(default_factory=SttCfg)
    tts: TtsCfg = Field(default_factory=TtsCfg)
    mic_enabled: bool = True
    mic_device: str = ""
    mic_endpoint_ms: int = Field(500, ge=0, le=2000)
