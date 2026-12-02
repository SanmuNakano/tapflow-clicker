from __future__ import annotations

import json

import pytest

from tapflow.config import ClickConfig, ConfigManager, IntervalUnit, SequencePoint, TargetMode
from tapflow.platform.base import ClickMode, MouseButton


def test_config_and_presets_round_trip(tmp_path):
    path = tmp_path / "sub" / "config.json"
    store = ConfigManager(path)
    assert store.settings.theme == "light" and store.settings.hotkey == "F6"
    assert len(store.settings.presets) == 3
    cfg = ClickConfig(interval_value=0.5, interval_unit=IntervalUnit.S, target_mode=TargetMode.SEQUENCE,
                      sequence_points=[SequencePoint(-50, 82, 300, MouseButton.RIGHT, ClickMode.DOUBLE)])
    store.settings.theme, store.settings.always_on_top, store.settings.hotkey = "dark", True, "Cmd+Shift+S"
    store.settings.active_config = cfg
    store.save_preset("双击流程", cfg)
    other = ConfigManager(path)
    assert (other.settings.theme, other.settings.always_on_top, other.settings.hotkey) == ("dark", True, "Cmd+Shift+S")
    assert other.settings.active_config == cfg
    loaded = other.load_preset("双击流程")
    assert loaded.cps == 2
    loaded.sequence_points.clear()
    assert other.load_preset("双击流程") == cfg
    other.delete_preset("双击流程")
    assert all(p.name != "双击流程" for p in ConfigManager(path).settings.presets)


def test_empty_sequence_persists_as_draft(tmp_path):
    store = ConfigManager(tmp_path / "config.json")
    store.settings.active_config.target_mode = TargetMode.SEQUENCE
    store.save()
    cfg = ConfigManager(store.path).settings.active_config
    assert cfg.target_mode == TargetMode.SEQUENCE and cfg.sequence_points == []
    with pytest.raises(ValueError):
        cfg.validate()


def test_partial_and_corrupt_settings(tmp_path):
    path = tmp_path / "config.json"
    path.write_text('{"theme":"dark","active_config":{"interval_value":50}}', encoding="utf-8")
    store = ConfigManager(path)
    assert store.settings.active_config.cps == 20
    assert store.settings.active_config.failsafe_enabled
    path.write_text("broken", encoding="utf-8")
    assert ConfigManager(path).notice


def test_failed_atomic_save_keeps_last_good_file_and_presets(tmp_path, monkeypatch):
    store = ConfigManager(tmp_path / "config.json")
    store.save()
    before = store.path.read_bytes()
    def fail(*args):
        raise OSError("disk full")
    monkeypatch.setattr("tapflow.config.os.replace", fail)
    with pytest.raises(OSError):
        store.save_preset("新方案", ClickConfig())
    assert store.path.read_bytes() == before
    assert [p for p in tmp_path.iterdir()] == [store.path]
    assert not any(p.name == "新方案" for p in store.settings.presets)


def test_named_preset_overwrite_and_invalid_name(tmp_path):
    store = ConfigManager(tmp_path / "config.json")
    store.save_preset("测试", ClickConfig())
    store.save_preset("测试", ClickConfig(interval_value=40))
    assert store.load_preset("测试").interval_ms == 40
    with pytest.raises(ValueError):
        store.save_preset(" ", ClickConfig())
