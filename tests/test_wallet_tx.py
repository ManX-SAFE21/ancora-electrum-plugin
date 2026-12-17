"""``bal.core.util.wallet_tx`` on a real Electrum wallet (#235).

Electrum 4.9.0 removed ``wallet.adb.get_transaction``; the plugin reads the
wallet's transactions through :func:`bal.core.util.wallet_tx`. This proves it
on a throw-away offline testnet wallet, on whichever Electrum is on
PYTHONPATH (4.8.3 and 4.9.0): a transaction added to the history is found
with its outputs, an unknown one is None.

Run (standalone or with pytest):
    QT_QPA_PLATFORM=offscreen PYTHONPATH=electrum-483 \\
        python3 -m pytest tests/test_wallet_tx.py
"""

import hashlib
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), os.pardir))
sys.path.insert(0, os.path.dirname(__file__))

import electrum_ecc as ecc
import flowkit as fk
import pytest
from electrum import constants
from electrum.bip32 import BIP32Node
from electrum.descriptor import get_singlesig_descriptor_from_legacy_leaf
from electrum.simple_config import SimpleConfig
from electrum.transaction import (
    PartialTransaction,
    PartialTxInput,
    PartialTxOutput,
    TxOutpoint,
    TxOutput,
)
from electrum.wallet import restore_wallet_from_text

from bal.core.util import wallet_tx

#: A throw-away key that pays the wallet (never used anywhere else).
_PAYER = ecc.ECPrivkey(bytes([5]) * 32)


@pytest.fixture
def wallet():
    """An offline testnet wallet from a fixed throw-away seed, no file kept.

    Testnet inside the test only: conftest puts the starting network back
    before each test. flowkit's event loop is stopped at the end (its thread
    is not a daemon: left running, pytest never exits).
    """
    constants.BitcoinTestnet.set_as_network()
    fk.ensure_event_loop()
    folder = tempfile.mkdtemp(prefix="bal_wallet_tx_")
    config = SimpleConfig({"electrum_path": folder, "testnet": True, "offline": True})
    seed = hashlib.sha256(b"bal wallet_tx test").digest()
    xprv = BIP32Node.from_rootseed(seed, xtype="p2wpkh").to_xprv(
        net=constants.BitcoinTestnet)
    path = os.path.join(folder, "w")
    yield restore_wallet_from_text(xprv, path=path, config=config)["wallet"]
    fk.stop_event_loop()


def _payment_to(address):
    """A signed transaction from ``_PAYER`` to *address*."""
    pub = _PAYER.get_public_key_bytes(compressed=True)
    desc = get_singlesig_descriptor_from_legacy_leaf(pubkey=pub.hex(),
                                                     script_type="p2wpkh")
    txin = PartialTxInput(prevout=TxOutpoint(txid=bytes(range(32)), out_idx=0))
    txin.script_descriptor = desc
    txin.witness_utxo = TxOutput(scriptpubkey=desc.expand().output_script,
                                 value=100_000)
    out = PartialTxOutput.from_address_and_value(address, 90_000)
    tx = PartialTransaction.from_io([txin], [out], locktime=0)
    tx.sign({pub: _PAYER.get_secret_bytes()})
    assert tx.is_complete()
    return tx


def test_a_transaction_of_the_history_is_found(wallet):
    """Added to the history, the transaction comes back with its output."""
    address = wallet.get_receiving_address()
    tx = _payment_to(address)
    assert wallet.adb.add_transaction(tx)
    found = wallet_tx(wallet, tx.txid())
    assert found is not None
    assert found.txid() == tx.txid()
    assert [o.address for o in found.outputs()] == [address]
    assert len(found.inputs()) == 1


def test_an_unknown_transaction_is_none(wallet):
    """A txid the wallet never saw answers None, without raising."""
    assert wallet_tx(wallet, "00" * 32) is None
