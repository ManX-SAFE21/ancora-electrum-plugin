"""A plugin on an Electrum it cannot work with stops, and does nothing (#237).

Electrum 4.9.0 removed two functions the plugin used (#235). The plugin went
on silently wrong: good signatures looked false and, after the first
delivery of a will in several deliveries, a Check built and sent twelve
copies that conflict with the deliveries in progress. Now
``bal.core.compat.missing()`` names what this Electrum lacks and, when it is
not empty, every flow stops: "Plugin stopped". Looking stays possible.

Here the incompatible Electrum is simulated by replacing the module
attribute ``bal.core.compat.missing`` (every caller reads it through the
module) with a function that names one missing function. The ``stopped``
fixture does it with pytest's ``monkeypatch``, so no other test module ever
sees it. Each test with a real wallet that stops also has its control with
the answer empty: a test that stopped only because the wallet or the world
is broken would pass without proving anything.

What is pinned, with the hold on:

* ``context.check_holds`` raises ``ElectrumIncompatible`` before every other
  hold; the Check's first phase answers "stopped" with the note and the
  result ``electrum_incompatible``;
* a whole Check on a real wallet with heirs and three fake will-executors
  (each with its own fee address) builds no copy, asks for no password and
  sends nothing, with and without a wallet password (owner rule);
* offline signing signs nothing and says "Plugin stopped"; merging a signed
  file raises ``MergeRefusedError`` and changes and saves nothing;
* the command line says "Plugin stopped" with the missing name and refuses
  the commands that sign and send;
* the red box of the Will tab shows and hides.

Test wallets: throw-away testnet keys made at every run (the wallets of
``tests/test_engine_merge.py``), three fake will-executors
(``tests/flowkit.py``). Nothing reaches the network.

Run (standalone or with pytest):
    QT_QPA_PLATFORM=offscreen PYTHONPATH=electrum-src \\
        python3 -m pytest tests/test_plugin_stopped.py
"""

import json
import os
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), os.pardir))
sys.path.insert(0, os.path.dirname(__file__))

import flowkit as fk
from electrum.transaction import tx_from_any
from electrum.util import MyEncoder
from PyQt6.QtWidgets import QApplication
from test_cli_controller_offline import Plugin
from test_engine_check_variables import CheckHost
from test_engine_merge import PW, _export, _maker, _valid

from bal.cli import controller as cli_controller
from bal.core import compat, delivery
from bal.core.will import Will
from bal.engine import check, context
from bal.engine import merge as engine_merge
from bal.engine import offline_sign as engine
from bal.engine.ui import CheckRun, RecordingUI, Step
from bal.gui.qt.widgets import CompatBanner

_APP = QApplication.instance() or QApplication(sys.argv)

#: What the simulated Electrum lacks.
LOST = "electrum.address_synchronizer.AddressSynchronizer.get_transaction"
MISSING = (LOST,)
#: A wallet with a password, and one without (owner rule: both, always).
PASSWORDS = [PW, None]
PASSWORD_IDS = ["password", "no password"]


@pytest.fixture
def stopped(monkeypatch):
    """The Electrum is incompatible: ``compat.missing()`` names ``LOST``.

    ``monkeypatch`` puts the real function back at the end of the test."""
    monkeypatch.setattr(compat, "missing", lambda: MISSING)


@pytest.fixture
def sessions(monkeypatch):
    """Opens sessions (one wallet each) that share the fake world.

    ``open_session(kind, password)``: ``kind`` as in
    ``tests/test_engine_merge.py`` ("keys", "watch"); ``password`` None for a
    wallet without one. Heirs alice and bob, three will-executors, each with
    its own fee address."""
    fk.ensure_event_loop()
    opened = []

    def open_session(kind="keys", password=PW):
        """A session with a wallet of *kind*, heirs and three will-executors."""
        monkeypatch.setattr(fk, "_make_wallet", _maker(kind))
        s = fk.Session(monkeypatch, mode="advanced", password=password)
        s.world.add_executor()
        monkeypatch.setattr(s.wallet, "is_up_to_date", lambda: True)
        fees = {we["address"] for we in s.world.executors.values()}
        assert len(s.world.executors) == len(fees) == 3
        opened.append(s)
        s.others = opened
        return s

    try:
        yield open_session
    finally:
        for s in opened:
            s.close()
        fk.stop_event_loop()


def _will_json(s):
    """The stored will of the wallet as text, to compare before and after."""
    return json.dumps(dict(s.wallet.db.get_dict("will")), sort_keys=True, cls=MyEncoder,
                      default=str)


def _password_questions(s):
    """The questions of the scripted owner that asked for the password."""
    return [q for q in s.user.asked if q[0] == "password"]


def _last_error(s):
    """The text of the last error popup the window showed, or None."""
    errors = [p[1] for p in s.bw.popups if p[0] == "error"]
    return errors[-1] if errors else None


# ------------------------------------------------------------- the hold


def test_stopped_fixture_reaches_the_callers(stopped):
    """Every caller reads ``compat.missing()`` through the module, so the
    replacement reaches them all."""
    assert compat.missing() == MISSING


def test_stopped_fixture_is_gone_after_the_test():
    """Other tests never see it: the real, cached ``missing`` is back."""
    assert hasattr(compat.missing, "cache_clear")
    assert compat.missing() == ()


def test_check_holds_raises_incompatible(stopped):
    """The hold carries its code, its text and what is missing."""
    host = type("Host", (), {})()
    with pytest.raises(delivery.ElectrumIncompatible) as caught:
        context.check_holds(host)
    assert caught.value.code == "electrum_incompatible"
    assert caught.value.missing == MISSING
    assert isinstance(caught.value, delivery.DeliveryHold)
    assert "Plugin stopped" in str(caught.value)


def test_check_holds_says_incompatible_before_the_other_holds(stopped):
    """Also when the settings could not be prepared: Electrum comes first."""
    host = type("Host", (), {})()
    host.settings_unavailable = True
    host.will_settings = {}
    with pytest.raises(delivery.ElectrumIncompatible):
        context.check_holds(host)


def test_check_holds_on_a_compatible_electrum_does_not_stop():
    """The control: with ``missing()`` empty the same call does not raise,
    and the settings hold is the next one."""
    host = type("Host", (), {})()
    context.check_holds(host)
    host.settings_unavailable = True
    with pytest.raises(delivery.DeliverySettingsUnavailable):
        context.check_holds(host)


# ------------------------------------------------- the Check, phase 1


class _HoldingHost(CheckHost):
    """The fake host of ``test_engine_check_variables`` whose
    ``init_class_variables`` starts, like the real one, with the holds."""

    def init_class_variables(self):
        """The first line of ``context.init_class_variables``."""
        self.calls.append(("init_class_variables",))
        context.check_holds(self)


def test_phase1_answers_stopped(stopped):
    """Phase 1: the step "stopped", the note, the result; nothing else."""
    with Plugin() as plugin:
        host = _HoldingHost(plugin)
        ui = RecordingUI()
        result = check.check_variables(host, CheckRun(), ui)
    assert result == check.Phase1Result("electrum_incompatible")
    assert result.legacy() == ("electrum_incompatible", None)
    assert ui.events == [
        ("step", Step.VARIABLES, "run", {}),
        ("step", Step.VARIABLES, "stopped", {}),
        ("note", "electrum_incompatible", {}),
    ]
    assert "electrum_incompatible" in check.VARIABLES_NOTES
    assert host.calls == [("init_class_variables",)]


# ------------------------------------------- a whole Check, real wallet


@pytest.mark.parametrize("password", PASSWORDS, ids=PASSWORD_IDS)
def test_whole_check_builds_and_sends_nothing(sessions, stopped, password):
    """Heirs, coins and three will-executors: the Check stops at the first
    phase. No copy, no password window, no check before a signature, no
    sending, no broadcast, the stored will unchanged; the dialog says
    "Plugin stopped" in red and offers only Close."""
    s = sessions("keys", password)
    assert len(s.bw.heirs) == 2 and len(s.world.executors) == 3
    before = _will_json(s)
    dialog = s.check()
    assert s.bw.willitems == {}
    assert _will_json(s) == before == "{}"
    assert _password_questions(s) == [] and s.user.warned == []
    assert s.world.pushed == [] and s.world.verified == []
    assert s.world.broadcast_log == []
    text = " ".join(str(line) for line in dialog.history)
    assert "Plugin stopped" in text and "Stopped" in text
    assert dialog.events == ["close-button"]


@pytest.mark.parametrize("password", PASSWORDS, ids=PASSWORD_IDS)
def test_whole_check_control_builds_and_sends(sessions, password):
    """The control of the test above: with the answer empty, the same
    wallet and world build three copies, sign them (asking the password
    only when the wallet has one) and send one to each of the three
    will-executors."""
    s = sessions("keys", password)
    s.check()
    assert len(_valid(s)) == 3
    assert len({url for url, _wid, _raw in s.world.pushed}) == 3
    assert len(s.world.pushed) == 3  # one copy for each will-executor
    assert bool(_password_questions(s)) == (password is not None)


@pytest.mark.parametrize("password", PASSWORDS, ids=PASSWORD_IDS)
def test_prepare_builds_nothing(sessions, stopped, password):
    """Will tab menu > Prepare: the owner is told, nothing is built."""
    s = sessions("keys", password)
    s.prepare()
    assert s.bw.willitems == {}
    assert _last_error(s) == compat.stopped_text()
    assert s.world.pushed == [] and _password_questions(s) == []


@pytest.mark.parametrize("password", PASSWORDS, ids=PASSWORD_IDS)
def test_menu_commands_are_refused(sessions, stopped, password):
    """Sign, Broadcast and Invalidate in the Will tab: each says "Plugin
    stopped" and does nothing."""
    s = sessions("keys", password)
    for run in (s.menu_sign, s.menu_broadcast, s.menu_invalidate):
        run()
        assert _last_error(s) == compat.stopped_text()
    assert s.world.pushed == [] and s.world.broadcast_log == []
    assert _password_questions(s) == [] and s.bw.willitems == {}


# ------------------------------------------------- offline signing, merge


def _file_items(s, path):
    """The will file at *path* as the offline computer loads it."""
    with open(path, encoding="utf-8") as f:
        items = s.bw._load_will_payload(json.load(f))
    Will.normalize_will(items, s.wallet)
    for item in items.values():
        item.set_status("IMPORTED", True)
    return items


@pytest.fixture
def stick(sessions):
    """The online watch-only computer built an unsigned will and exported
    it: ``(online session, offline session with the keys, path of the file)``.
    Built with a compatible Electrum (this fixture runs before ``stopped``
    is applied inside the test)."""
    folder = tempfile.mkdtemp(prefix="bal_stopped_")
    online = sessions("watch", None)
    online.check()
    assert len(_valid(online)) == 3
    path = _export(online, folder, "will.json")
    offline = sessions("keys", PW)
    return online, offline, path


def test_offline_signing_signs_nothing_when_stopped(stick, monkeypatch):
    """``sign_file`` on an incompatible Electrum: the error is the "Plugin
    stopped" text, nothing is signed, no copy gets a signature. The control
    (compatible) signs the three copies of the same file."""
    _online, offline, path = stick
    items = _file_items(offline, path)
    result, _outcome = engine.sign_file(offline.wallet, items, PW)
    assert result.error is None and len(result.signed) == 3

    items = _file_items(offline, path)
    monkeypatch.setattr(compat, "missing", lambda: MISSING)
    result, outcome = engine.sign_file(offline.wallet, items, PW)
    assert result.error == compat.stopped_text() and "Plugin stopped" in result.error
    assert result.signed == []
    assert not any(w.get_status("COMPLETE") for w in items.values())
    for item in items.values():
        assert not any(txin.sigs_ecdsa for txin in tx_from_any(str(item.tx)).inputs())
    assert outcome.signed == 0 and outcome.unsigned == 3


def test_merge_is_refused_and_changes_nothing(stick, monkeypatch):
    """``merge_will`` of a good signed file on an incompatible Electrum:
    ``MergeRefusedError`` with the "Plugin stopped" text; the will items, the
    stored will and the saved state are exactly as before and nothing is
    saved. The control (compatible) merges the same file."""
    online, offline, path = stick
    items = _file_items(offline, path)
    result, _outcome = engine.sign_file(offline.wallet, items, PW)
    assert result.error is None
    signed = {wid: w.to_dict() for wid, w in items.items()}

    def imported():
        """A fresh copy of the signed file, as the Merge loads it."""
        return online.bw._load_will_payload(json.loads(json.dumps(signed, cls=MyEncoder)))

    saves = []
    real_save = online.bw.save_willitems
    monkeypatch.setattr(online.bw, "save_willitems",
                        lambda: saves.append(1) or real_save())
    before_items = {wid: w.to_dict() for wid, w in online.bw.willitems.items()}
    before_stored = _will_json(online)

    with monkeypatch.context() as m:
        m.setattr(compat, "missing", lambda: MISSING)
        with pytest.raises(engine_merge.MergeRefusedError) as caught:
            engine_merge.merge_will(online.bw, imported())
    assert compat.stopped_text() in str(caught.value)
    assert {wid: w.to_dict() for wid, w in online.bw.willitems.items()} == before_items
    assert _will_json(online) == before_stored
    assert saves == []
    assert not any(w.get_status("COMPLETE") for w in online.bw.willitems.values())

    ids, error = engine_merge.merge_will(online.bw, imported())
    assert len(ids) == 3 and error is None and saves
    assert all(w.get_status("COMPLETE") for w in _valid(online).values())


# ------------------------------------------------------- the command line


def test_cli_text_says_what_is_missing():
    """The command-line text: "Plugin stopped", nothing was done, and the
    names this Electrum lacks (for the diagnosis)."""
    text = cli_controller._delivery_hold_message(
        delivery.ElectrumIncompatible(MISSING + ("electrum.util.bfh",)))
    assert "Plugin stopped" in text
    assert LOST in text and "electrum.util.bfh" in text
    assert "nothing was built, signed or sent" in text


@pytest.mark.parametrize("password", PASSWORDS, ids=PASSWORD_IDS)
def test_cli_sign_and_send_are_refused(sessions, stopped, password):
    """``bal_sign_transactions`` and the sending to the will-executors
    (they use ``_refuse_when_held``) answer with the "Plugin stopped" text
    and the missing name; nothing is signed or sent."""
    s = sessions("keys", password)
    for method, args in (("sign_transactions", (password,)),
                         ("push_transactions_to_willexecutors", ())):
        out = s.cli(method, *args)
        assert "raised" in out, out
        kind, _sep, text = out["raised"].partition(": ")
        assert kind == "UserFacingException"
        assert "Plugin stopped" in text and LOST in text
    assert s.world.pushed == [] and s.bw.willitems == {}


def test_cli_will_check_builds_nothing(sessions, stopped):
    """The command-line Check (it passes through ``init_class_variables``)
    builds and sends nothing either."""
    s = sessions("keys", PW)
    s.cli("will_check")
    assert s.world.pushed == [] and not s.wallet.db.get_dict("will")


# ----------------------------------------------------------------- the GUI


def test_banner_shows_and_hides():
    """The red box of the Will tab: shown with its two texts when
    "stopped", hidden again with ``None``."""
    box = CompatBanner()
    assert box.isHidden() and box.kind is None
    box.show_state("stopped", compat.stopped_text(), compat.STOPPED_DETAIL)
    assert box.kind == "stopped" and not box.isHidden()
    assert box.big.text() == compat.stopped_text()
    assert box.small.text() == compat.STOPPED_DETAIL
    assert not box.small.isHidden()
    assert "#C62828" in box.styleSheet()
    box.show_state("stopped", "Only the big text")
    assert box.small.isHidden()
    box.show_state(None)
    assert box.kind is None and box.isHidden()


def test_window_banner_follows_missing(sessions, monkeypatch):
    """``BalWindow.update_compat_banner``: shown with the real answer
    non-empty, hidden when it is empty."""
    s = sessions("keys", PW)
    s.bw.compat_banner = CompatBanner()
    s.bw.update_compat_banner()
    assert s.bw.compat_banner.isHidden()
    with monkeypatch.context() as m:
        m.setattr(compat, "missing", lambda: MISSING)
        s.bw.update_compat_banner()
        assert not s.bw.compat_banner.isHidden()
        assert s.bw.compat_banner.big.text() == compat.stopped_text()
    s.bw.update_compat_banner()
    assert s.bw.compat_banner.isHidden()
