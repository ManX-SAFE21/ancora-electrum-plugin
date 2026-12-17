"""The plugin's own ECDSA check of a signature (#235).

Electrum 4.9.0 removed ``Transaction.verify_sig_for_txin``. The plugin used it
inside a ``try/except`` that answers "not valid", so on 4.9.0 EVERY signature
silently became "not valid" and no test said so. These tests prove the check
directly, on a real signature made by Electrum, on every Electrum version:
a good signature is valid; another key's, one over changed outputs and one
that is not SIGHASH_ALL are not; garbage never raises.

Run (standalone or with pytest):
    QT_QPA_PLATFORM=offscreen PYTHONPATH=electrum-483 \\
        python3 -m pytest tests/test_signature_check.py
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), os.pardir))

import electrum_ecc as ecc
import pytest
from electrum import constants
from electrum.descriptor import get_singlesig_descriptor_from_legacy_leaf
from electrum.transaction import (
    PartialTransaction,
    PartialTxInput,
    PartialTxOutput,
    Sighash,
    TxOutpoint,
    TxOutput,
)

from bal.engine import signatures


@pytest.fixture(autouse=True)
def _testnet():
    """Testnet for these tests only (at import it leaked to other modules).

    conftest's autouse fixture puts the starting network back after each test.
    """
    constants.BitcoinTestnet.set_as_network()

#: Throw-away keys, never used anywhere else.
_KEY = ecc.ECPrivkey(bytes([7]) * 32)
_OTHER = ecc.ECPrivkey(bytes([9]) * 32)
_PUB = _KEY.get_public_key_bytes(compressed=True)
_OTHER_PUB = _OTHER.get_public_key_bytes(compressed=True)


def _signed_tx():
    """A one-input p2wpkh testnet transaction, signed by ``_KEY``."""
    desc = get_singlesig_descriptor_from_legacy_leaf(
        pubkey=_PUB.hex(), script_type="p2wpkh")
    txin = PartialTxInput(prevout=TxOutpoint(txid=bytes(range(32)), out_idx=0))
    txin.script_descriptor = desc
    txin.witness_utxo = TxOutput(scriptpubkey=desc.expand().output_script,
                                 value=100_000)
    out = PartialTxOutput(scriptpubkey=desc.expand().output_script, value=90_000)
    tx = PartialTransaction.from_io([txin], [out], locktime=0)
    tx.sign({_PUB: _KEY.get_secret_bytes()})
    signature = tx.inputs()[0].sigs_ecdsa[_PUB]
    return tx, signature


def test_a_good_signature_is_valid():
    """A signature Electrum made with the input's key is proven."""
    tx, signature = _signed_tx()
    assert signature[-1] == Sighash.ALL
    assert signatures._is_valid(tx, 0, _PUB, signature) is True


def test_another_keys_signature_is_not_valid():
    """The same signature does not count for another key."""
    tx, signature = _signed_tx()
    assert signatures._is_valid(tx, 0, _OTHER_PUB, signature) is False


def test_a_signature_over_changed_outputs_is_not_valid():
    """Changing an output after the signature breaks it."""
    tx, signature = _signed_tx()
    tx.outputs()[0].value = 80_000
    tx.invalidate_ser_cache()
    assert signatures._is_valid(tx, 0, _PUB, signature) is False


def test_a_signature_that_is_not_sighash_all_is_not_valid():
    """Only SIGHASH_ALL counts: another kind lets the outputs change."""
    tx, signature = _signed_tx()
    weak = signature[:-1] + bytes([Sighash.NONE])
    assert signatures._is_valid(tx, 0, _PUB, weak) is False


def test_garbage_is_not_valid_and_raises_nothing():
    """An unreadable signature is simply not valid."""
    tx, _signature = _signed_tx()
    assert signatures._is_valid(tx, 0, _PUB, b"\x30\x01\x01") is False
    assert signatures._is_valid(tx, 0, b"\x02" + bytes(32), b"") is False


if __name__ == "__main__":
    import pytest

    sys.exit(pytest.main([__file__, "-q"]))
