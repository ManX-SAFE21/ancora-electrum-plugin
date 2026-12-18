"""An Electrum newer than the tested one is announced, never stopped (#236).

``bal/manifest.json`` names the newest Electrum the plugin was tested on
(``tested_electrum_version``). When the running Electrum is newer in
major.minor (4.10 after 4.9, 5.0) the plugin only warns:

* ``compat.newer()`` is True (cached, logged once);
* the Will tab shows an orange box (``CompatBanner("newer")``); the red
  "Plugin stopped" box wins when ``compat.missing()`` is not empty;
* the command line adds ``electrum_warning`` to the answers of
  ``will_status``, ``will_check`` and ``will_prepare``.

``newer`` and ``missing`` are ``lru_cache``d: the tests replace them with
``monkeypatch`` (and clear the cache wherever the real one is called).

Run (standalone or with pytest):
    QT_QPA_PLATFORM=offscreen PYTHONPATH=electrum-src \\
        python3 -m pytest tests/test_electrum_newer.py
"""

import asyncio
import inspect
import json
import os
import sys
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), os.pardir))

from PyQt6.QtWidgets import QApplication

from bal.cli import commands
from bal.core import compat
from bal.gui.qt.widgets import CompatBanner
from bal.gui.qt.window import BalWindow

_APP = QApplication.instance() or QApplication(sys.argv)

MANIFEST = Path(__file__).resolve().parent.parent / "bal" / "manifest.json"


@pytest.fixture
def fresh_newer():
    """The real ``compat.newer`` with an empty cache, before and after."""
    compat.newer.cache_clear()
    yield
    compat.newer.cache_clear()


# ------------------------------------------------------------ the versions


@pytest.mark.parametrize("version, tested, expected", [
    ("4.9.0", "4.9.0", False),
    ("4.9.1", "4.9.0", False),
    ("4.8.3", "4.9.0", False),
    ("4.10.0", "4.9.0", True),
    ("4.10.0b1", "4.9.0", True),
    ("5.0.0", "4.9.0", True),
    ("4.9.0", "4.10", False),
    ("", "4.9.0", False),
    ("?", "4.9.0", False),
    ("4.10.0", "", False),
    ("garbage", "also garbage", False),
    (None, "4.9.0", False),
    ("4.10.0", None, False),
])
def test_is_newer(version, tested, expected):
    assert compat.is_newer(version, tested) is expected


@pytest.mark.parametrize("text, expected", [
    ("4.9.0", (4, 9)),
    ("4.10.0b1", (4, 10)),
    (" 4.9", (4, 9)),
    ("5.0", (5, 0)),
    ("4", None),
    ("abc", None),
    ("", None),
    ("?", None),
    (None, None),
])
def test_major_minor(text, expected):
    assert compat.major_minor(text) == expected


# ------------------------------------------------------------ the manifest


def test_manifest_values():
    data = json.loads(MANIFEST.read_text(encoding="utf-8"))
    tested = compat.tested_electrum_version()
    assert tested == data["tested_electrum_version"]
    assert compat.major_minor(tested) is not None
    assert compat.plugin_version() == data["version"]


# ------------------------------------------------------------ newer()


def test_newer_false_on_running_electrum(fresh_newer):
    """The Electrum we run (4.8.3 or 4.9.0) is not newer than the manifest."""
    assert compat.newer() is False


def test_newer_true_and_logged(fresh_newer, monkeypatch, caplog):
    monkeypatch.setattr(compat, "electrum_version", lambda: "4.10.0")
    messages = []
    monkeypatch.setattr(compat._logger, "warning", messages.append)
    assert compat.newer() is True
    assert compat.newer() is True  # cached: logged once only
    assert len(messages) == 1
    assert "4.10.0" in messages[0] and compat.tested_electrum_version() in messages[0]


def test_newer_false_without_tested_version(fresh_newer, monkeypatch):
    monkeypatch.setattr(compat, "electrum_version", lambda: "4.10.0")
    monkeypatch.setattr(compat, "tested_electrum_version", lambda: "")
    assert compat.newer() is False


def test_newer_never_raises(fresh_newer, monkeypatch):
    def boom():
        raise RuntimeError("x")

    monkeypatch.setattr(compat, "electrum_version", boom)
    assert compat.newer() is False


def test_newer_detail(monkeypatch):
    monkeypatch.setattr(compat, "electrum_version", lambda: "4.10.0")
    monkeypatch.setattr(compat, "tested_electrum_version", lambda: "4.9.0")
    version = json.loads(MANIFEST.read_text(encoding="utf-8"))["version"]
    assert compat.newer_detail() == ("4.10.0", version, "4.9")


def test_newer_detail_tested_unknown(monkeypatch):
    monkeypatch.setattr(compat, "tested_electrum_version", lambda: "")
    assert compat.newer_detail()[2] == "?"


# ------------------------------------------------------------ the box


def test_banner_newer():
    box = CompatBanner()
    assert box.isHidden() and box.kind is None
    box.show_state("newer", compat.newer_text(), "small line")
    assert box.kind == "newer" and not box.isHidden()
    assert "#E8730C" in box.styleSheet()
    assert "#B35600" in box.styleSheet()
    assert box.big.text() == compat.newer_text()
    assert box.small.text() == "small line"
    assert not box.icon.pixmap().isNull()
    box.show_state(None)
    assert box.kind is None and box.isHidden()


class _FakeWindow:
    """What ``BalWindow.update_compat_banner`` reads: the box."""

    def __init__(self):
        self.compat_banner = CompatBanner()


@pytest.fixture
def versions(monkeypatch):
    monkeypatch.setattr(compat, "electrum_version", lambda: "4.10.0")
    monkeypatch.setattr(compat, "tested_electrum_version", lambda: "4.9.0")


def test_window_missing_wins_over_newer(monkeypatch, versions):
    monkeypatch.setattr(compat, "missing", lambda: ("some.name",))
    monkeypatch.setattr(compat, "newer", lambda: True)
    win = _FakeWindow()
    BalWindow.update_compat_banner(win)
    assert win.compat_banner.kind == "stopped"
    assert not win.compat_banner.isHidden()


def test_window_newer_box(monkeypatch, versions):
    monkeypatch.setattr(compat, "missing", lambda: ())
    monkeypatch.setattr(compat, "newer", lambda: True)
    win = _FakeWindow()
    BalWindow.update_compat_banner(win)
    box = win.compat_banner
    assert box.kind == "newer" and not box.isHidden()
    assert box.big.text() == compat.newer_text()
    assert "4.10.0" in box.small.text()
    assert "4.9" in box.small.text()
    assert compat.plugin_version() in box.small.text()


def test_window_hidden_when_all_fine(monkeypatch):
    monkeypatch.setattr(compat, "missing", lambda: ())
    monkeypatch.setattr(compat, "newer", lambda: False)
    win = _FakeWindow()
    win.compat_banner.show_state("newer", "x")
    BalWindow.update_compat_banner(win)
    assert win.compat_banner.kind is None
    assert win.compat_banner.isHidden()


# ------------------------------------------------------------ the CLI


@pytest.mark.parametrize("newer_value", [True, False])
def test_with_newer_warning_dict(monkeypatch, newer_value):
    monkeypatch.setattr(compat, "newer", lambda: newer_value)
    original = {"valid": True, "n": 1}
    result = commands._with_newer_warning(original)
    assert original == {"valid": True, "n": 1}  # never changed in place
    if newer_value:
        assert result["electrum_warning"] == compat.newer_text_english()
        assert result is not original
        assert {k: v for k, v in result.items() if k != "electrum_warning"} == original
    else:
        assert result == original and "electrum_warning" not in result


@pytest.mark.parametrize("value", [["a", "b"], "text", None, 5])
def test_with_newer_warning_not_a_dict(monkeypatch, value):
    monkeypatch.setattr(compat, "newer", lambda: True)
    assert commands._with_newer_warning(value) is value


@pytest.mark.parametrize("name, method", [
    ("will_status", "will_status"),
    ("will_check", "will_check"),
    ("will_prepare", "prepare_will"),
])
@pytest.mark.parametrize("newer_value", [True, False])
def test_commands_add_warning(monkeypatch, name, method, newer_value):
    """The three commands call the controller method and add the warning."""
    calls = []

    async def fake_call(plugin, wallet, called, *args, **kwargs):
        calls.append(called)
        return {"valid": True}

    monkeypatch.setattr(commands, "_call_off_loop", fake_call)
    monkeypatch.setattr(compat, "newer", lambda: newer_value)
    func = getattr(commands, name)
    func = inspect.unwrap(func)  # the plain coroutine behind @plugin_command
    result = asyncio.run(func(None, wallet=None, plugin=None))
    assert calls == [method]
    if newer_value:
        assert result == {"valid": True, "electrum_warning": compat.newer_text_english()}
    else:
        assert result == {"valid": True}


def test_other_commands_without_warning(monkeypatch):
    """will_autorebuild is not one of the three: no warning added."""
    async def fake_call(plugin, wallet, called, *args, **kwargs):
        return {"result": "valid"}

    monkeypatch.setattr(commands, "_call_off_loop", fake_call)
    monkeypatch.setattr(compat, "newer", lambda: True)
    func = commands.will_autorebuild
    func = inspect.unwrap(func)  # the plain coroutine behind @plugin_command
    assert asyncio.run(func(None, wallet=None, plugin=None)) == {"result": "valid"}


