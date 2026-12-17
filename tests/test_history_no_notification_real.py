"""The will's local copies stay silent on a real Electrum wallet (#90, #235).

``tests/test_history_no_notification.py`` checks the plugin with a fake
``adb``. This file runs the plugin's ``Will._add_transaction_to_history`` on
a real throw-away offline testnet wallet, on whichever Electrum is on
PYTHONPATH (4.8.3 and 4.9.0), and listens to Electrum's own
``adb_added_tx`` event (the one behind the "new transaction" notification):

- a copy added by the plugin is stored in the wallet but raises no event;
- the same kind of transaction added the default way raises the event, so
  the listener really works and the first check is not empty.

Run (standalone or with pytest):
    QT_QPA_PLATFORM=offscreen PYTHONPATH=electrum-490 \\
        python3 -m pytest tests/test_history_no_notification_real.py
"""

import asyncio
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), os.pardir))
sys.path.insert(0, os.path.dirname(__file__))

from electrum import util

# The offline testnet wallet and the payment builder of the #235 test.
from test_wallet_tx import _payment_to, wallet  # noqa: F401  (pytest fixture)

from bal.core.will import Will


def _added_events(action):
    """The txids of the ``adb_added_tx`` events raised while *action* runs.

    Electrum runs a plain callback on its event loop, so the loop is flushed
    (a no-op coroutine waited for) before the list is read.
    """
    seen = []

    def on_added(adb, txid, tx):
        # Kept as a local name until the end: Electrum holds callbacks weakly.
        seen.append(txid)

    util.register_callback(on_added, ["adb_added_tx"])
    try:
        action()
        loop = util.get_asyncio_loop()
        asyncio.run_coroutine_threadsafe(asyncio.sleep(0.05), loop).result(timeout=5)
    finally:
        util.unregister_callback(on_added)
    return seen


def test_the_plugin_adds_a_copy_without_the_new_transaction_event(wallet):  # noqa: F811
    """Stored in the wallet, but no "new transaction" event."""
    tx = _payment_to(wallet.get_receiving_address())
    events = _added_events(
        lambda: Will._add_transaction_to_history(wallet, tx, tx.txid()))
    assert events == []
    assert wallet.db.get_transaction(tx.txid()) is not None


def test_the_default_add_raises_the_event(wallet):  # noqa: F811
    """Control: the default add is announced, so the listener works."""
    tx = _payment_to(wallet.get_receiving_address())
    events = _added_events(lambda: wallet.adb.add_transaction(tx))
    assert events == [tx.txid()]
