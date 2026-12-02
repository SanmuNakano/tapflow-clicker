from __future__ import annotations

import json

import pytest

from tapflow.config import ClickConfig, ConfigManager, InputKind, IntervalUnit, SequencePoint, TargetMode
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


def test_keyboard_settings_and_presets_round_trip(tmp_path):
    store = ConfigManager(tmp_path / "config.json")
    store.settings.active_config = ClickConfig(input_kind="keyboard", key_name="Return", click_mode=ClickMode.DOUBLE)
    store.save_preset("回车", store.settings.active_config)
    raw = json.loads(store.path.read_text(encoding="utf-8"))
    assert (raw["active_config"]["input_kind"], raw["active_config"]["key_name"]) == ("keyboard", "Enter")
    other = ConfigManager(store.path)
    expected = ClickConfig(input_kind=InputKind.KEYBOARD, key_name="Enter", click_mode=ClickMode.DOUBLE)
    assert other.settings.active_config == other.load_preset("回车") == expected


@pytest.mark.parametrize("old_name", ["柔和防检测", "柔和防检测 (180ms ±40ms)"])
def test_previous_config_loads_mouse_defaults_and_migrates_builtin(tmp_path, old_name):
    path = tmp_path / "config.json"
    natural = "自然节奏 (180ms ±40ms)"
    assert ConfigManager(path).settings.presets[-1].name == natural
    path.write_text(json.dumps(dict(version=2, theme="dark", active_config={"interval_value": 23}, presets=[
        dict(name=old_name, config={"interval_value": 180, "jitter_ms": 40}, builtin=True),
        dict(name="我的方案", config={"interval_value": 11}),
    ])), encoding="utf-8")
    store = ConfigManager(path)
    assert not store.notice and store.settings.theme == "dark"
    assert store.settings.active_config == ClickConfig(interval_value=23, input_kind=InputKind.MOUSE, key_name="Space")
    assert [p.name for p in store.settings.presets] == [natural, "我的方案"]
    assert store.settings.presets[0].builtin and store.load_preset(natural) == ClickConfig(interval_value=180, jitter_ms=40)
    assert ConfigManager(path).load_preset("我的方案") == ClickConfig(interval_value=11)


def test_legacy_v1_user_preset_keeps_its_name(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps(dict(version=1, current={"interval_ms": 25},
                                    presets={"柔和防检测": {"interval_ms": 37}})), encoding="utf-8")
    store = ConfigManager(path)
    assert store.settings.active_config == ClickConfig(interval_value=25, start_delay_sec=2)
    assert store.load_preset("柔和防检测") == ClickConfig(interval_value=37, start_delay_sec=2)


def test_renamed_builtin_preserves_conflicting_user_preset(tmp_path):
    name = "自然节奏 (180ms ±40ms)"
    path = tmp_path / "config.json"
    path.write_text(json.dumps(dict(version=2, presets=[
        dict(name="柔和防检测", config={"interval_value": 180}, builtin=True),
        dict(name=name, config={"interval_value": 11}),
    ])), encoding="utf-8")
    store = ConfigManager(path)
    assert not store.notice and len(store.settings.presets) == 2
    assert store.settings.presets[0].builtin and store.settings.presets[0].config.interval_ms == 180
    assert store.load_preset(name).interval_ms == 11
