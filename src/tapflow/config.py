from __future__ import annotations

import json
import math
import os
import tempfile
import threading
from copy import deepcopy
from dataclasses import asdict, dataclass, field, fields, replace
from enum import Enum
from pathlib import Path
from typing import Optional, Union

from .platform.base import ClickMode, HotkeySpec, MouseButton, normalize_key_name


class InputKind(str, Enum):
    MOUSE = "mouse"
    KEYBOARD = "keyboard"


class TargetMode(str, Enum):
    CURSOR = "cursor"
    FIXED = "fixed"
    SEQUENCE = "sequence"


class StopCondition(str, Enum):
    MANUAL = "manual"
    COUNT = "count"
    DURATION = "duration"


class IntervalUnit(str, Enum):
    MS = "ms"
    S = "s"
    MIN = "min"

    @property
    def milliseconds(self) -> int:
        return _UNIT_MS[self]


_UNIT_MS = {IntervalUnit.MS: 1, IntervalUnit.S: 1000, IntervalUnit.MIN: 60000}
MAX_START_DELAY_SEC = 10


def _number(value: float) -> bool:
    return type(value) in (float, int) and math.isfinite(value)


@dataclass
class SequencePoint:
    x: int
    y: int
    delay_ms: int = 100  # Wait after this point, including the last point in a loop.
    button: MouseButton = MouseButton.LEFT
    click_mode: ClickMode = ClickMode.SINGLE
    label: str = ""

    def validate(self) -> None:
        if type(self.x) is not int or type(self.y) is not int:
            raise ValueError("序列坐标须为整数")
        if type(self.delay_ms) is not int or self.delay_ms < 0:
            raise ValueError("点后延迟须为非负整数毫秒")
        MouseButton(self.button)
        if self.click_mode not in (ClickMode.SINGLE, ClickMode.DOUBLE):
            raise ValueError("序列点支持单击或双击")
        if not isinstance(self.label, str):
            raise ValueError("坐标标签须为字符串")


@dataclass
class ClickConfig:
    interval_value: float = 100
    interval_unit: IntervalUnit = IntervalUnit.MS
    jitter_ms: float = 0
    start_delay_sec: float = 0
    button: MouseButton = MouseButton.LEFT
    click_mode: ClickMode = ClickMode.SINGLE
    target_mode: TargetMode = TargetMode.CURSOR
    fixed_x: int = 100
    fixed_y: int = 100
    sequence_points: list[SequencePoint] = field(default_factory=list)
    stop_condition: StopCondition = StopCondition.MANUAL
    max_clicks: int = 100
    max_duration_sec: float = 30
    failsafe_enabled: bool = True
    input_kind: str = InputKind.MOUSE
    key_name: str = "Space"

    @property
    def interval_ms(self) -> float:
        return self.interval_value * IntervalUnit(self.interval_unit).milliseconds

    @property
    def cps(self) -> float:
        """Nominal click actions per second, before jitter."""
        return 1000.0 / self.interval_ms

    def validate(self, for_run: bool = True) -> None:
        if not _number(self.interval_value) or not _number(self.interval_ms) or self.interval_ms < 1:
            raise ValueError("点击间隔须为至少 1 毫秒的有限数值")
        if not _number(self.jitter_ms) or self.jitter_ms < 0:
            raise ValueError("随机抖动须为非负毫秒数")
        if not _number(self.start_delay_sec) or not 0 <= self.start_delay_sec <= MAX_START_DELAY_SEC:
            raise ValueError(f"启动延迟须为 0–{MAX_START_DELAY_SEC} 秒")
        if not _number(self.max_duration_sec) or self.max_duration_sec <= 0:
            raise ValueError("限定时长须为正数")
        if type(self.max_clicks) is not int or self.max_clicks < 1:
            raise ValueError("限定次数须为正整数")
        if type(self.fixed_x) is not int or type(self.fixed_y) is not int:
            raise ValueError("固定坐标须为整数")
        if type(self.failsafe_enabled) is not bool:
            raise ValueError("紧急停止设置须为布尔值")
        InputKind(self.input_kind)
        self.key_name = normalize_key_name(self.key_name)
        MouseButton(self.button)
        ClickMode(self.click_mode)
        TargetMode(self.target_mode)
        StopCondition(self.stop_condition)
        if not isinstance(self.sequence_points, list):
            raise ValueError("多点序列须为列表")
        for point in self.sequence_points:
            if not isinstance(point, SequencePoint):
                raise ValueError("无效的序列点")
            point.validate()
        mouse_sequence = self.input_kind == InputKind.MOUSE and self.target_mode == TargetMode.SEQUENCE
        if for_run and mouse_sequence and not self.sequence_points:
            raise ValueError("请先添加一个序列点")
        if (for_run and not mouse_sequence and self.click_mode == ClickMode.HOLD
                and self.stop_condition == StopCondition.COUNT and self.max_clicks != 1):
            raise ValueError("持续按住只按下一次，请将次数设为 1 或选择手动停止、限定时长")


@dataclass
class Preset:
    name: str
    config: ClickConfig
    builtin: bool = False


_NATURAL_RHYTHM = "自然节奏 (180ms ±40ms)"
_OLD_RHYTHM_NAMES = {"柔和防检测", "柔和防检测 (180ms ±40ms)"}


def _builtin_presets() -> list[Preset]:
    return [
        Preset("日常通用 (100ms)", ClickConfig(), True),
        Preset("极速连点 (15ms)", ClickConfig(interval_value=15), True),
        Preset(_NATURAL_RHYTHM, ClickConfig(interval_value=180, jitter_ms=40), True),
    ]


@dataclass
class AppSettings:
    theme: str = "light"
    always_on_top: bool = False
    hotkey: str = "F6"
    active_config: ClickConfig = field(default_factory=lambda: ClickConfig(start_delay_sec=2))
    presets: list[Preset] = field(default_factory=_builtin_presets)

    def validate(self) -> None:
        if not isinstance(self.theme, str) or type(self.always_on_top) is not bool:
            raise ValueError("无效的外观设置")
        if not isinstance(self.hotkey, str):
            raise ValueError("无效的快捷键")
        HotkeySpec.parse(self.hotkey)
        self.active_config.validate(for_run=False)
        names = set()
        for preset in self.presets:
            if not isinstance(preset.name, str) or not preset.name.strip() or preset.name in names:
                raise ValueError("方案名称须非空且唯一")
            if type(preset.builtin) is not bool:
                raise ValueError("无效的内置方案标记")
            names.add(preset.name)
            preset.config.validate(for_run=False)


def _decode_config(raw: dict) -> ClickConfig:
    if not isinstance(raw, dict):
        raise ValueError("无效的点击配置")
    values = {f.name: raw[f.name] for f in fields(ClickConfig) if f.name in raw}
    for key, enum in (("input_kind", InputKind), ("interval_unit", IntervalUnit), ("button", MouseButton),
                      ("click_mode", ClickMode), ("target_mode", TargetMode),
                      ("stop_condition", StopCondition)):
        if key in values:
            values[key] = enum(values[key])
    entries = values.get("sequence_points", [])
    if not isinstance(entries, list):
        raise ValueError("多点序列须为列表")
    points = []
    for item in entries:
        point = SequencePoint(**item)
        point.button = MouseButton(point.button)
        point.click_mode = ClickMode(point.click_mode)
        points.append(point)
    values["sequence_points"] = points
    cfg = ClickConfig(**values)
    cfg.validate(for_run=False)
    return cfg


def _legacy_config(raw: dict) -> ClickConfig:
    """Version 1 stored an interval in milliseconds even when the display unit was seconds."""
    unit = IntervalUnit(raw.get("unit", "ms"))
    fixed = raw.get("fixed", {"x": 100, "y": 100})
    points = [
        dict(**s["point"], delay_ms=round(s.get("wait_ms", 100)),
             button=s.get("button", "left"), click_mode=s.get("mode", "single"))
        for s in raw.get("steps", [])
    ]
    return _decode_config(dict(
        interval_value=raw.get("interval_ms", 100) / _UNIT_MS[unit], interval_unit=unit,
        jitter_ms=raw.get("jitter_ms", 0), start_delay_sec=raw.get("delay_s", 2),
        target_mode={"follow": "cursor", "fixed": "fixed", "multi": "sequence"}[raw.get("target", "follow")],
        fixed_x=fixed["x"], fixed_y=fixed["y"], sequence_points=points,
        button=raw.get("button", "left"), click_mode=raw.get("mode", "single"),
        stop_condition={"manual": "manual", "count": "count", "time": "duration"}[raw.get("stop", "manual")],
        max_clicks=raw.get("count", 100), max_duration_sec=raw.get("duration_s", 30),
        failsafe_enabled=raw.get("failsafe", True),
    ))


_INVALID = (ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError)
_READ_ERRORS = (OSError,) + _INVALID


class ConfigManager:
    """Load on construction. Preset operations commit to disk before updating settings."""

    def __init__(self, path: Optional[Union[str, Path]] = None):
        self.path = Path(path).expanduser() if path is not None else Path.home() / ".tapflow_clicker/config.json"
        self._lock = threading.RLock()
        self.settings = AppSettings()
        self.notice = ""
        self.load()

    def load(self) -> AppSettings:
        with self._lock:
            self.notice = ""
            try:
                with self.path.open(encoding="utf-8") as stream:
                    data = json.load(stream)
                settings = self._decode(data)
                settings.validate()
            except FileNotFoundError:
                settings = AppSettings()
            except _READ_ERRORS:
                self.notice = "配置读取失败，已使用默认设置"
                settings = AppSettings()
            self.settings = settings
            return settings

    def _decode(self, data: dict) -> AppSettings:
        if not isinstance(data, dict):
            raise ValueError("无效的配置文件")
        legacy = data.get("version") == 1 or "current" in data
        settings = AppSettings(
            theme=data.get("theme", "light"), hotkey=data.get("hotkey", "F6"),
            always_on_top=data.get("pinned" if legacy else "always_on_top", False),
            active_config=_legacy_config(data.get("current", {})) if legacy
            else _decode_config(data.get("active_config", {})),
        )
        if "presets" in data:
            # Keep the new builtins alongside version 1's named presets.
            if legacy:
                entries = ({"name": name, "config": cfg} for name, cfg in data["presets"].items())
            else:
                entries = data["presets"]
                if not isinstance(entries, list):
                    raise ValueError("无效的方案列表")
                settings.presets = []
            presets = {p.name: p for p in settings.presets}
            for entry in entries:
                try:
                    name = entry["name"]
                    if not isinstance(name, str) or not name.strip():
                        raise ValueError("无效的方案名称")
                    config = (_legacy_config if legacy else _decode_config)(entry["config"])
                    builtin = entry.get("builtin", False)
                    if type(builtin) is not bool:
                        raise ValueError("无效的内置方案标记")
                    presets[name] = Preset(name, config, builtin)
                except _INVALID:
                    self.notice = "已跳过损坏的方案"
            settings.presets = list(presets.values())
            names = set(presets)
            for preset in settings.presets:
                if preset.builtin and preset.name in _OLD_RHYTHM_NAMES:
                    name = _NATURAL_RHYTHM
                    suffix = 2
                    while name in names:  # Preserve user presets that already use the new name.
                        name = f"{_NATURAL_RHYTHM} ({suffix})"
                        suffix += 1
                    preset.name = name
                    names.add(name)
        return settings

    def save(self, settings: Optional[AppSettings] = None) -> None:
        with self._lock:
            candidate = self.settings if settings is None else settings
            candidate.validate()
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = None
            try:
                with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=self.path.parent,
                                                 delete=False) as stream:
                    tmp = Path(stream.name)
                    json.dump(dict(version=2, **asdict(candidate)), stream, ensure_ascii=False,
                              indent=2, allow_nan=False)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(tmp, self.path)
            finally:
                if tmp is not None:
                    tmp.unlink(missing_ok=True)
            self.settings = candidate

    def save_preset(self, name: str, config: ClickConfig) -> None:
        name = name.strip()
        if not name:
            raise ValueError("请输入方案名称")
        with self._lock:
            presets = {p.name: p for p in self.settings.presets}
            if name in presets and presets[name].builtin:
                raise ValueError("内置方案不能覆盖")
            presets[name] = Preset(name, deepcopy(config))
            self.save(replace(self.settings, presets=list(presets.values())))

    def load_preset(self, name: str) -> ClickConfig:
        """Activate and persist an independent copy of the named preset."""
        with self._lock:
            presets = {p.name: p for p in self.settings.presets}
            config = deepcopy(presets[name].config)
            self.save(replace(self.settings, active_config=config))
            return config

    def delete_preset(self, name: str) -> None:
        with self._lock:
            presets = {p.name: p for p in self.settings.presets}
            if presets[name].builtin:
                raise ValueError("内置方案不能删除")
            del presets[name]
            self.save(replace(self.settings, presets=list(presets.values())))
