"""An old will must not be able to replace the new one (#239).

The will-executors keep every copy they received. When an heir is removed the
new will is smaller, so at the same rate it pays less in total: if it was still
unconfirmed on the old one's date, the old copy could replace it (BIP125: more
in total and more per vB) and pay the removed heir. Seen on a real Bitcoin Core
regtest node with one delivery, several deliveries and a multisig. The new will
now pays the smallest extra that prevents it, and only when it is needed.

Here, without a node: the rule is read on the signed bytes the will-executors
received. Three fake will-executors, throw-away wallets, nothing on the network.

Run (standalone or with pytest):
    QT_QPA_PLATFORM=offscreen PYTHONPATH=electrum-src \\
        python3 -m pytest tests/test_old_will_cannot_replace.py
"""

import os
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), os.pardir))
sys.path.insert(0, os.path.dirname(__file__))

import flowkit as fk
from electrum.transaction import Transaction
from test_engine_merge import (  # noqa: F401 - world is the fixture
    _export,
    _merge,
    _sign_offline,
    world,
)

# Test value: the password of the throw-away test wallets.
PW = "flowkit-test"
D = [fk.ts(2030, 3, 1), fk.ts(2031, 3, 1), fk.ts(2032, 3, 1)]
THREE = {"alice": "50%", "bob": "30%", "carol": "20%"}
TWO = {"alice": "60%", "bob": "40%"}
#: Carol in every delivery, then removed.
EVERY = ([{"alice": "10%", "bob": "10%", "carol": "10%"},
          {"alice": "10%", "bob": "10%", "carol": "10%"},
          {"alice": "20%", "bob": "10%", "carol": "10%"}],
         [{"alice": "20%", "bob": "10%"}, {"alice": "20%", "bob": "10%"},
          {"alice": "20%", "bob": "20%"}])
#: Carol only in the last delivery, then removed: delivery 1 looks the same.
LAST = ([{"alice": "10%", "bob": "10%", "carol": "0%"},
         {"alice": "10%", "bob": "10%", "carol": "0%"},
         {"alice": "20%", "bob": "20%", "carol": "20%"}],
        [{"alice": "10%", "bob": "10%"}, {"alice": "10%", "bob": "10%"},
         {"alice": "30%", "bob": "30%"}])


@pytest.fixture
def make(monkeypatch):
    """Opens flowkit sessions: ADVANCED, three will-executors, synchronized."""
    fk.ensure_event_loop()
    made = []

    def _make(fee=50, password=PW):
        """One session with alice, bob and carol."""
        s = fk.Session(monkeypatch, mode="advanced", password=password,
                       fee=fee, locktime=D[0])
        s.world.add_executor()
        monkeypatch.setattr(s.wallet, "is_up_to_date", lambda: True)
        s.set_heirs(**THREE)
        made.append(s)
        return s

    yield _make
    for s in made:
        s.close()
    fk.stop_event_loop()


def _table(s, rows):
    """Store the table of the three deliveries."""
    s.set_instalments(*zip(D, rows, strict=True))


def _copy(tx, chain):
    """``(fee, vsize, locktime)`` of a first delivery; None for a later one,
    which spends no coin of ``chain`` (``{txid: raw}``, the network)."""
    if any(i.prevout.txid.hex() not in chain for i in tx.inputs()):
        return None
    value = sum(Transaction(chain[i.prevout.txid.hex()]).outputs()[i.prevout.out_idx].value
                for i in tx.inputs())
    return value - tx.output_value(), tx.estimated_size(), tx.locktime


def _sent(sessions, seen=()):
    """The :func:`_copy` of the signed first deliveries sent and not in
    ``seen``; their ids are the second value."""
    out, ids = [], set()
    for s in sessions:
        for _url, _wid, raw in s.world.pushed:
            tx = Transaction(raw)
            copy = _copy(tx, sessions[0].world.broadcast)
            if copy and tx.is_complete() and tx.txid() not in seen:
                out.append(copy)
                ids.add(tx.txid())
    return out, ids


def _safe(old, new):
    """No old copy can replace a new one, whatever the length of the
    signatures: less in total, or at least half a sat/vB less."""
    assert old and new
    assert max(n[2] for n in new) < min(o[2] for o in old)
    return all(o[0] <= n[0] + o[1] * 0.1 or n[0] / n[1] >= o[0] / o[1] + 0.5
               for o in old for n in new)


def _rate(copies):
    """The lowest rate paid by ``copies``, whole sat/vB."""
    return int(min(fee / size for fee, size, _lock in copies))


def _change(s, change, go=None):
    """Send the will, ``change()`` it, send it again: ``(old, new)`` copies."""
    go = go or s.check
    go()
    old, ids = _sent([s])
    change()
    go()
    return old, _sent([s], ids)[0]


@pytest.mark.parametrize("password", [PW, None])
@pytest.mark.parametrize("fee", [2, 10, 50, 100])
def test_heir_removed(make, fee, password):
    """One sat/vB more, whatever the rate; the setting does not change and
    a second Check has nothing to do."""
    s = make(fee, password)
    old, new = _change(s, lambda: s.set_heirs(**TWO))
    assert _safe(old, new)
    assert (_rate(old), _rate(new)) == (fee, fee + 1)
    assert s.bw.will_settings["baltx_fees"] == fee
    items, sent = set(s.bw.willitems), len(s.world.pushed)
    s.check()
    assert set(s.bw.willitems) == items and len(s.world.pushed) == sent
    assert not s.user.asked


def test_heir_removed_from_the_command_line(make):
    """The same with the ``bal_*`` commands."""
    s = make()

    def go():
        """Prepare, sign and send."""
        for args in (("prepare_will",), ("sign_transactions", PW), ("broadcast_command",)):
            result = s.cli(*args)
            assert "returned" in result, result

    old, new = _change(s, lambda: s.set_heirs(**TWO), go)
    assert _safe(old, new) and _rate(new) == 51


def test_no_extra_when_it_is_not_needed(make):
    """An heir added, new shares, funds received: the rate chosen."""
    s = make()
    s.set_heirs(**TWO)
    for change in (lambda: s.set_heirs(**THREE),
                   lambda: s.set_heirs(alice="40%", bob="40%", carol="20%"),
                   s.add_coin):
        old, new = _change(s, change)
        assert _safe(old, new) or _rate(old) == _rate(new) == 50
        assert _rate(new) == 50


def test_two_heirs_removed_one_after_the_other(make):
    """The second removal is safe against both old wills."""
    s = make()
    first, _ = _change(s, lambda: s.set_heirs(**TWO))
    old, new = _change(s, lambda: s.set_heirs(alice="100%"))
    assert _safe(old, new) and _safe(first, new)


def test_heir_removed_and_lower_rate(make):
    """The old will pays the old, higher rate: the new one stays above it."""
    s = make(100)

    def change():
        """Carol out, 10 sat/vB."""
        s.set_heirs(**TWO)
        s.set_fee(10)

    old, new = _change(s, change)
    assert _safe(old, new) and _rate(new) == 101


@pytest.mark.parametrize("tables,rate", [(EVERY, 51), (LAST, 50)])
def test_heir_removed_from_several_deliveries(make, tables, rate):
    """Every delivery of the new chain pays the same rate. With Carol only in
    the last one, delivery 1 keeps its size: the old one cannot replace it."""
    s = make()
    _table(s, tables[0])

    def change():
        """Carol out of the heirs and of the table."""
        s.set_heirs(**TWO)
        _table(s, tables[1])

    old, new = _change(s, change)
    assert _safe(old, new) and _rate(new) == rate


def test_heir_of_the_last_delivery_and_backup_copy_only(make):
    """Carol only in the last delivery, and the new will has only the backup
    copy: one output less, so delivery 1 (same heirs) could be replaced by the
    old one, which brings Carol's delivery back."""
    s = make()
    _table(s, LAST[0])
    s.check()
    old, _ids = _sent([s])
    s.set_heirs(**TWO)
    _table(s, LAST[1])
    s.plugin.NO_WILLEXECUTOR.set(True)
    for executor in s.world.executors.values():
        executor["selected"] = False
    s.prepare()
    new = [_copy(w.tx, s.world.broadcast) for w in s.bw.willitems.values()
           if w.get_status("VALID") and not w.we]
    new = [copy for copy in new if copy]
    assert _safe(old, new) and _rate(new) == 51


def test_heir_removed_multisig(world):  # noqa: F811
    """2-of-3: A signs, B signs A's file, A merges and sends."""
    folder = tempfile.mkdtemp(prefix="bal_old_")
    a = world("msA")
    a.set_heirs(**THREE)

    def go():
        """One round of both signers."""
        a.check()
        path = _export(a, folder, "a.json")
        _merge(a, _sign_offline(world("msB"), path, folder, "ab.json"))
        a.check()

    go()
    old, ids = _sent(a.others)
    a.set_heirs(**TWO)
    go()
    new, _ids = _sent(a.others, ids)
    assert _safe(old, new) and _rate(new) == _rate(old) + 1
