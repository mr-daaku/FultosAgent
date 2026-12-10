"""Typed sections of settings.yaml."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class PlanCfg(BaseModel):
    enabled: bool = True
    role: Literal["fast", "reasoning", "coding"] = "reasoning"
    max_steps_in_plan: int = Field(12, ge=2, le=12)
    timeout_s: float = Field(25, gt=0)


class OrientCfg(BaseModel):
    enabled: bool = True


class VerifyCfg(BaseModel):
    enabled: bool = True
    poll_tries: int = Field(3, ge=1, le=3)
    poll_ms: int = Field(400, ge=0, le=400)


class RecoverCfg(BaseModel):
    reflect_after_failures: int = Field(2, ge=1)
    max_reflections_per_step: int = Field(2, ge=0, le=2)
    max_replans: int = Field(3, ge=0, le=3)
    ask_after_failures: int = Field(3, ge=1)


class FastPathCfg(BaseModel):
    enabled: bool = False
    cache: bool = True
    compiler: bool = True
    events: bool = True
    parallel: bool = False
    grounding: bool = False
    edge_cdp: bool = False
    launch_index: bool = True
    hedge_ms: int = Field(800, ge=0, le=2000)
    confidence: float = Field(.70, ge=.70, le=1)
    timeout_s: float = Field(2.3, ge=.2, le=10)


class AgentCfg(BaseModel):
    max_steps: int = Field(15, ge=1)
    max_task_seconds: int = 600
    max_parallel_tasks: int = Field(3, ge=1, le=3)
    progress_mode: Literal["off", "key_steps", "every_step", "plan"] = "plan"
    quiet_hours: str = ""
    plan: PlanCfg = Field(default_factory=PlanCfg)
    orient: OrientCfg = Field(default_factory=OrientCfg)
    verify: VerifyCfg = Field(default_factory=VerifyCfg)
    recover: RecoverCfg = Field(default_factory=RecoverCfg)
    fast_path: FastPathCfg = Field(default_factory=FastPathCfg)


class DesktopCfg(BaseModel):
    backend: Literal["auto", "agent_desktop", "native"] = "auto"
    binary: str = ""
    version_pin: str = ""
    timeout_s: float = Field(20, gt=0, le=20)
    snapshot_max_rows: int = Field(150, ge=1)
    allow_headed: bool = False


class CursorCfg(BaseModel):
    enabled: bool = True
    svg_path: str = "assets/cursor.svg"
    size_px: int = 48
    hotspot: tuple[int, int] = (24, 14)
    keep_visible: bool = True
    speed: Literal["fast", "normal", "human"] = "normal"
    show_label: bool = True


class InputCfg(BaseModel):
    mode: Literal["auto", "uia", "postmsg", "real"] = "auto"
    pause_when_user_active: bool = True
    restore_cursor_position: bool = True


class ScreenCfg(BaseModel):
    share_with_models: bool = False
    max_image_edge: int = 1280
    capture_format: Literal["png", "jpg"] = "png"


class StorageCfg(BaseModel):
    screenshot_retention_days: int = 7
    db_path: str = "data/fultos.db"


class SecurityCfg(BaseModel):
    mode: Literal["strict", "normal", "trusted"] = "normal"
    confirm_timeout_s: int = 120
    kill_hotkey: str = "ctrl+alt+shift+k"


class ChannelCfg(BaseModel):
    enabled: bool = False


class ChannelsCfg(BaseModel):
    telegram: ChannelCfg = Field(default_factory=ChannelCfg)
    voice: ChannelCfg = Field(default_factory=ChannelCfg)


class ApiCfg(BaseModel):
    host: str = "127.0.0.1"
    port: int = 8765
