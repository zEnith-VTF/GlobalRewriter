"""Offline tests for lossless updates and downgrade protection."""

import codecs
import json
import tomllib

import pytest

from global_rewriter import config, migrations


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
@pytest.mark.parametrize("bom", [b"", codecs.BOM_UTF8])
@pytest.mark.parametrize("explicit", [False, True])
def test_upgrade_only_changes_top_level_and_keeps_first_backup(tmp_path, newline, bom, explicit):
    path = tmp_path / "config.toml"
    version = "schema_version = 1 # user note\n" if explicit else ""
    text = (
        "# header\n" + version + '[api]\nmodel = "custom" # keep\n'
        '[prompts]\ntranslate = """Line 1\n[api]\nschema_version = 1\nLine 2"""\n'
    ).replace("\n", newline)
    original = bom + text.encode()
    path.write_bytes(original)
    cfg, warnings = config.load_config(path)
    assert not warnings and cfg.schema_version == 2
    assert cfg.api.model == "custom" and "schema_version = 1" in cfg.prompts.translate
    expected = text.replace("version = 1", "version = 2", 1) if explicit else "schema_version = 2" + newline + text
    assert path.read_bytes() == bom + expected.encode()
    backup = tmp_path / "config.toml.v1.bak"
    assert backup.read_bytes() == original
    modified = path.stat().st_mtime_ns
    config.load_config(path)
    assert path.stat().st_mtime_ns == modified
    assert backup.read_bytes() == original


def test_existing_backup_and_direct_write_without_prior_load(tmp_path):
    path = tmp_path / "config.toml"
    path.write_bytes(b"# original\n[api]\n")
    backup = tmp_path / "config.toml.v1.bak"
    backup.write_bytes(b"earlier backup")
    config.update_ui_settings_in_config("en", config_path=path)
    assert tomllib.loads(path.read_text())["schema_version"] == 2
    assert backup.read_bytes() == b"earlier backup"


def test_no_upgrade_when_backup_cannot_be_created(tmp_path, monkeypatch):
    path = tmp_path / "config.toml"
    path.write_bytes(b"[ui]\n")
    monkeypatch.setattr(migrations.os, "link", lambda *args: pytest.fail("unexpected link"))
    (tmp_path / "config.toml.v1.bak").mkdir()
    cfg, warnings = config.load_config(path)
    assert warnings and cfg.schema_version == 1
    assert path.read_bytes() == b"[ui]\n"


@pytest.mark.parametrize("version", ["3", '"2"', "true", "2.0", "0", "-1", "[]"])
@pytest.mark.parametrize("language", ["en", "zh-CN"])
def test_invalid_or_newer_config_never_written(tmp_path, version, language):
    path = tmp_path / "config.toml"
    raw = f'schema_version = {version}\n[ui]\nui_language="{language}"\n[new]\nx = 100\n'.encode()
    path.write_bytes(raw)
    cfg, warnings = config.load_config(path)
    assert cfg.schema_version != 2 and warnings and "config.toml" in warnings[0]
    assert ("禁止写入" in warnings[0]) == (language == "zh-CN")
    with pytest.raises(migrations.UnsupportedSchema):
        config.update_api_settings_in_config("https://example.org", "test", "", path)
    with pytest.raises(migrations.UnsupportedSchema):
        config.update_ui_settings_in_config("auto", config_path=path)
    assert path.read_bytes() == raw and not list(tmp_path.glob("*.bak"))


@pytest.mark.parametrize("version", [True, None, "2", 2.0, 0, -1, 99])
def test_state_guard_on_load_and_save(tmp_path, version):
    path = tmp_path / "state.json"
    original = json.dumps({"schema_version": version, "future": ["extra"]}).encode()
    path.write_bytes(original)
    warnings = []
    state = config.load_state(path, warnings=warnings)
    assert warnings and "state.json" in warnings[0]
    config.save_state(state, path)
    assert path.read_bytes() == original


def test_state_idempotent_migration_preserves_extensions(tmp_path):
    path = tmp_path / "state.json"
    path.write_text(json.dumps({"last_target_lang": "简体中文", "extra": 7}), encoding="utf8")
    state = config.load_state(path)
    assert state.schema_version == 2 and state.last_target_lang == "zh-CN"
    data = json.loads(path.read_bytes())
    assert data == {"schema_version": 2, "last_target_lang": "zh-CN", "extra": 7}
    modified = path.stat().st_mtime_ns
    assert config.load_state(path) == state
    assert path.stat().st_mtime_ns == modified
    config.save_state(state, path)
    assert json.loads(path.read_bytes())["extra"] == 7


def test_new_files_start_at_current_schema(tmp_path, monkeypatch):
    for fallback in (False, True):
        if fallback:
            monkeypatch.setattr(config, "_find_example_config_path", lambda: None)
        path = tmp_path / str(fallback) / "config.toml"
        assert not config.load_config(path)[1]
        assert tomllib.loads(path.read_text(encoding="utf8"))["schema_version"] == 2
        assert not path.with_suffix(".toml.v1.bak").exists()
