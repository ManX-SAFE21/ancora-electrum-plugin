"""Is this Electrum one the plugin can work with? (#237)

Electrum 4.9.0 removed two functions the plugin used (#235). The plugin went
on without an error, but wrong: good signatures looked false, and after the
first delivery of a will in several deliveries a Check built and sent twelve
copies that conflict with the deliveries in progress (probe of 2026-12-17,
plugin 0.8.1 on Electrum 4.9.0). A version number cannot tell this in
advance, so the plugin looks at what is really there: every Electrum name
it needs to build, sign, check signatures, send, invalidate, date or read
the wallet's history (:data:`REQUIRED`, with the keyword arguments it
passes). When one is missing, :func:`missing` names it and
``bal.engine.context.check_holds`` stops every flow ("Plugin stopped",
``bal.core.delivery.ElectrumIncompatible``): looking stays possible,
nothing is built, signed or sent.

No Qt (``bal/core`` rule). Never raises: a name that cannot be read counts
as missing.
"""

import functools
import importlib
import importlib.resources
import inspect
import json
import re

from electrum.logging import get_logger

from ..i18n import N_, _
from .brand import NAME

_logger = get_logger(__name__)

#: "Plugin stopped" (#237): the one text of the hold, shown by the Check,
#: Prepare, the Sign / Broadcast / Invalidate commands, the offline signing,
#: the merge of a signed file and the red box of the Will tab. The name
#: goes in through ``{}`` (never translated, see ``bal.core.brand``): show
#: it with :func:`stopped_text`.
STOPPED = N_(
    "Plugin stopped: this version of Electrum is not compatible with "
    "{}. Update {}. Nothing is signed or sent."
)
#: The small line under :data:`STOPPED` in the red box.
STOPPED_DETAIL = N_(
    "The will already sent to the will-executors does not change. You can "
    "still look at the heirs, the will and its history."
)

#: "Newer Electrum" (#236): the orange box of the Will tab when this
#: Electrum is newer (major.minor) than the newest one the plugin was tested
#: on. Owner's own words (2026-12-17). It warns only: nothing is stopped.
NEWER = N_(
    "This version of Electrum is newer than the ones tested with {}. "
    "Before signing or sending, check whether there is an update of {}."
)
#: The small line under :data:`NEWER`: running Electrum, plugin name,
#: plugin version, tested Electrum (major.minor).
NEWER_DETAIL = N_("Electrum {} — {} {} tested up to Electrum {} · safe21.io")


def stopped_text():
    """:data:`STOPPED` translated, with the plugin name."""
    return _(STOPPED).format(NAME, NAME)


def newer_text():
    """:data:`NEWER` translated, with the plugin name."""
    return _(NEWER).format(NAME, NAME)


def newer_text_english():
    """:data:`NEWER` in English, for the CLI (which stays English)."""
    return NEWER.format(NAME, NAME)

#: The Electrum names the plugin needs, with the keyword arguments it passes
#: to them. Listed from the plugin's calls on the paths that build, sign,
#: check signatures, send, invalidate, date or read the wallet (2026-12-17,
#: checked on Electrum 4.8.3 and 4.9.0). A new call to Electrum on those
#: paths belongs here too (``tests/test_compat.py`` checks the list itself).
REQUIRED = (
    # Build
    ("electrum.transaction.PartialTransaction.from_io", ("locktime", "version")),
    ("electrum.transaction.PartialTransaction.from_tx", ()),
    ("electrum.transaction.PartialTransaction.set_rbf", ()),
    ("electrum.transaction.PartialTransaction.remove_signatures", ()),
    ("electrum.transaction.PartialTransaction.BIP69_sort", ("outputs",)),
    ("electrum.transaction.PartialTransaction.add_info_from_wallet", ()),
    ("electrum.transaction.PartialTransaction.signature_count", ()),
    ("electrum.transaction.PartialTransaction.combine_with_other_psbt", ()),
    ("electrum.transaction.PartialTransaction.is_complete", ()),
    ("electrum.transaction.PartialTxOutput.from_address_and_value", ()),
    ("electrum.transaction.PartialTxInput", ("prevout",)),
    ("electrum.transaction.TxOutpoint", ("txid", "out_idx")),
    ("electrum.transaction.Transaction.txid", ()),
    ("electrum.transaction.Transaction.inputs", ()),
    ("electrum.transaction.Transaction.outputs", ()),
    ("electrum.transaction.Transaction.is_complete", ()),
    ("electrum.transaction.Transaction.estimated_size", ()),
    ("electrum.transaction.Transaction.input_value", ()),
    ("electrum.transaction.Transaction.output_value", ()),
    ("electrum.transaction.Transaction.get_fee", ()),
    ("electrum.transaction.Transaction.get_output_idxs_from_address", ()),
    ("electrum.transaction.Transaction.add_info_from_network", ()),
    ("electrum.transaction.Transaction.serialize_to_network", ("include_sigs",)),
    ("electrum.transaction.Transaction.serialize_witness", ()),
    ("electrum.transaction.Transaction.input_script", ()),
    ("electrum.transaction.tx_from_any", ()),
    ("electrum.transaction.TxInput.value_sats", ()),
    ("electrum.transaction.TxInput.witness_elements", ()),
    ("electrum.transaction.TxInput.is_taproot", ()),
    ("electrum.descriptor.Descriptor.get_all_pubkeys", ()),
    # Sign and check signatures
    ("electrum.wallet.Abstract_Wallet.sign_transaction", ("ignore_warnings",)),
    ("electrum.wallet.Abstract_Wallet.can_sign", ()),
    ("electrum.wallet.Abstract_Wallet.add_input_info", ()),
    ("electrum.wallet.Abstract_Wallet.add_output_info", ()),
    ("electrum.wallet.Abstract_Wallet.get_script_descriptor_for_address", ()),
    ("electrum.wallet.Abstract_Wallet.has_keystore_encryption", ()),
    ("electrum.wallet.Abstract_Wallet.check_password", ()),
    ("electrum.wallet.Abstract_Wallet.is_watching_only", ()),
    ("electrum.transaction.Sighash.ALL", ()),
    ("electrum.transaction.script_GetOp", ()),
    ("electrum.transaction.Transaction.serialize_preimage", ("sighash",)),
    ("electrum.crypto.sha256d", ()),
    ("electrum_ecc.ECPubkey.ecdsa_verify", ()),
    ("electrum_ecc.ecdsa_sig64_from_der_sig", ()),
    # Send, invalidate, network
    ("electrum.network.Network.broadcast_transaction", ("timeout",)),
    ("electrum.network.Network.run_from_another_thread", ("timeout",)),
    ("electrum.network.Network.get_instance", ()),
    ("electrum.network.Network.send_http_on_proxy", ()),
    ("electrum.network.Network.blockchain", ()),
    ("electrum.network.Network.get_server_height", ()),
    ("electrum.blockchain.Blockchain.is_tip_stale", ()),
    ("electrum.blockchain.Blockchain.height", ()),
    ("electrum.fee_policy.FeeTimeEstimates.eta_target_to_fee", ()),
    ("electrum.wallet.Abstract_Wallet.set_label", ()),
    # Read the wallet: coins, history, labels; dates
    ("electrum.wallet.Abstract_Wallet.get_utxos", ()),
    ("electrum.wallet.Abstract_Wallet.get_addresses", ()),
    ("electrum.wallet.Abstract_Wallet.is_mine", ()),
    ("electrum.wallet.Abstract_Wallet.is_up_to_date", ()),
    ("electrum.wallet.Abstract_Wallet.dust_threshold", ()),
    ("electrum.wallet.Abstract_Wallet.get_change_addresses_for_new_transaction", ()),
    ("electrum.wallet.Abstract_Wallet.get_tx_info", ()),
    ("electrum.wallet.Abstract_Wallet.get_label_for_txid", ()),
    ("electrum.wallet.Abstract_Wallet.get_all_labels", ()),
    ("electrum.wallet.Abstract_Wallet.clear_tx_parents_cache", ()),
    ("electrum.wallet.Abstract_Wallet.save_db", ()),
    ("electrum.wallet.Abstract_Wallet.get_keystore", ()),
    ("electrum.address_synchronizer.AddressSynchronizer.add_transaction",
     ("is_new", "allow_unrelated")),
    ("electrum.address_synchronizer.AddressSynchronizer.remove_transaction", ()),
    ("electrum.address_synchronizer.AddressSynchronizer.get_spender", ()),
    ("electrum.address_synchronizer.AddressSynchronizer.get_tx_height", ()),
    ("electrum.address_synchronizer.AddressSynchronizer.get_tx_fee", ()),
    ("electrum.address_synchronizer.AddressSynchronizer.get_txin_address", ()),
    ("electrum.address_synchronizer.AddressSynchronizer.get_addr_outputs", ()),
    ("electrum.address_synchronizer.TX_HEIGHT_LOCAL", ()),
    ("electrum.address_synchronizer.TX_HEIGHT_FUTURE", ()),
    ("electrum.util.TxMinedInfo.height", ()),
    ("electrum.wallet_db.WalletDB.get_transaction", ()),
    ("electrum.wallet_db.WalletDB.get_spent_outpoint", ()),
    ("electrum.wallet_db.WalletDB.get_dict", ()),
    ("electrum.wallet_db.WalletDB.get", ()),
    ("electrum.wallet_db.WalletDB.put", ()),
    ("electrum.bitcoin.NLOCKTIME_MIN", ()),
    ("electrum.bitcoin.NLOCKTIME_MAX", ()),
    ("electrum.bitcoin.NLOCKTIME_BLOCKHEIGHT_MAX", ()),
    ("electrum.bitcoin.is_address", ("net",)),
    ("electrum.bitcoin.is_segwit_address", ()),
    ("electrum.util.bfh", ()),
    ("electrum.util.UnrelatedTransactionException", ()),
    ("electrum.stored_dict.register_name", ()),
)

#: Attributes of a new ``PartialTxInput`` the plugin reads or WRITES. The
#: name-mangled ones matter most: the plugin sets them (``will.py``,
#: ``engine/sign.py``, ``heirs.py``) and, if Electrum renamed them, the
#: write would silently create a new attribute that nothing reads.
TXIN_ATTRIBUTES = (
    "prevout", "nsequence", "script_sig", "witness", "witness_utxo",
    "script_descriptor", "sigs_ecdsa", "redeem_script", "witness_script",
    "is_mine", "_trusted_value_sats", "_TxInput__address",
    "_TxInput__scriptpubkey", "_TxInput__value_sats",
)

def _resolve(path):
    """The object called *path*: the longest importable module, then attributes."""
    parts = path.split(".")
    for end in range(len(parts), 0, -1):
        try:
            obj = importlib.import_module(".".join(parts[:end]))
        except ImportError:
            continue
        for name in parts[end:]:
            obj = getattr(obj, name)
        return obj
    raise ImportError(path)


def _undecorated(func, name):
    """The function called *name* behind decorators (Electrum's ``profiler``).

    Electrum 4.9.0 wraps ``add_transaction`` in ``@profiler``: the wrapper
    ``do_profile(*args, **kw_args)`` hides the real parameters and sets no
    ``__wrapped__``; the real function is a closure cell called *name*.
    """
    func = inspect.unwrap(func)
    if getattr(func, "__name__", None) == name:
        return func
    for cell in getattr(func, "__closure__", None) or ():
        inner = cell.cell_contents
        if inspect.isfunction(inner):
            found = _undecorated(inner, name)
            if getattr(found, "__name__", None) == name:
                return found
    return func


def _parameters(obj, name):
    """The parameter names of the callable *obj* (a class: its constructor)."""
    if isinstance(obj, (classmethod, staticmethod)):
        obj = obj.__func__
    if inspect.isclass(obj):
        if hasattr(obj, "_fields"):  # a NamedTuple such as TxOutpoint
            return set(obj._fields)
        # WHY the whole MRO: PartialTxInput.__init__ takes *args, **kwargs
        # and passes them to TxInput.__init__, which names them.
        params = set()
        for klass in obj.__mro__:
            init = klass.__dict__.get("__init__")
            if init is not None and klass is not object:
                params |= set(inspect.signature(init).parameters)
        return params
    return set(inspect.signature(_undecorated(obj, name)).parameters)


def _check_required(required):
    """The entries of *required* that are missing, as readable strings."""
    lost = []
    for path, kwargs in required:
        try:
            obj = _resolve(path)
        except Exception:
            lost.append(path)
            continue
        if not kwargs:
            continue
        try:
            params = _parameters(obj, path.rsplit(".", 1)[-1])
        except Exception:
            lost.append("{} (parameters unreadable)".format(path))
            continue
        absent = [k for k in kwargs if k not in params]
        if absent:
            lost.append("{}({})".format(path, ", ".join(absent)))
    return lost


def _check_txin():
    """The :data:`TXIN_ATTRIBUTES` a new ``PartialTxInput`` lacks."""
    try:
        from electrum.transaction import PartialTxInput, TxOutpoint
        txin = PartialTxInput(prevout=TxOutpoint(txid=bytes(32), out_idx=0))
    except Exception:
        return ["electrum.transaction.PartialTxInput (cannot be built)"]
    return ["PartialTxInput.{}".format(a) for a in TXIN_ATTRIBUTES
            if not hasattr(txin, a)]


@functools.lru_cache(maxsize=1)
def missing():
    """The Electrum names the plugin needs and this Electrum lacks.

    Empty on a compatible Electrum. Computed once: Electrum's code does not
    change while it runs. Never raises.
    """
    try:
        lost = _check_required(REQUIRED) + _check_txin()
    except Exception as e:  # never stop the plugin's start on a bug here
        _logger.error(f"compatibility check failed: {e!r}")
        return ("compatibility check failed",)
    if lost:
        _logger.error("this Electrum lacks what the plugin needs: " + "; ".join(lost))
    return tuple(lost)


def _manifest():
    """``bal/manifest.json`` as a dict, ``{}`` if unreadable (never raises).

    Read with ``importlib.resources``: the plugin runs from a zip.
    """
    try:
        package = __package__.rpartition(".")[0] if __package__ else "bal"
        text = (importlib.resources.files(package)
                .joinpath("manifest.json").read_text(encoding="utf-8"))
        data = json.loads(text)
        return data if isinstance(data, dict) else {}
    except Exception as e:
        _logger.warning(f"manifest.json not read: {e!r}")
        return {}


def tested_electrum_version():
    """The newest Electrum the plugin was tested on (``tested_electrum_version``
    in the manifest), or ``""`` when missing."""
    value = _manifest().get("tested_electrum_version")
    return value if isinstance(value, str) else ""


def plugin_version():
    """The plugin version from the manifest, or ``"?"``."""
    value = _manifest().get("version")
    return value if isinstance(value, str) else "?"


def major_minor(version):
    """``(major, minor)`` of a version text (``"4.10.0b1"`` -> ``(4, 10)``),
    or ``None`` when it does not start with two numbers."""
    match = re.match(r"\s*(\d+)\.(\d+)", version or "")
    if not match:
        return None
    return int(match.group(1)), int(match.group(2))


def is_newer(version, tested):
    """True when *version* is newer than *tested* in major.minor.

    Only the first two numbers count (owner, 2026-12-17): a bug-fix release
    such as 4.9.1 after a test on 4.9.0 does not warn, 4.10 and 5.0 do.
    Unreadable versions never warn: the stop of #237 covers what really
    broke, this box is only a reminder.
    """
    running, known = major_minor(version), major_minor(tested)
    if running is None or known is None:
        return False
    return running > known


@functools.lru_cache(maxsize=1)
def newer():
    """True when this Electrum is newer than the tested one (#236).

    Computed once and logged once (also for the CLI, which has no box).
    Never raises.
    """
    try:
        version, tested = electrum_version(), tested_electrum_version()
        result = is_newer(version, tested)
    except Exception as e:
        _logger.warning(f"newer Electrum check failed: {e!r}")
        return False
    if result:
        _logger.warning(
            f"Electrum {version} is newer than the newest tested with the "
            f"plugin ({tested}): check for an update of the plugin")
    return result


def newer_detail():
    """The values of :data:`NEWER_DETAIL` but the name: running Electrum,
    plugin version, tested Electrum as major.minor."""
    known = major_minor(tested_electrum_version())
    tested = "{}.{}".format(*known) if known else "?"
    return electrum_version(), plugin_version(), tested


def newer_detail_text():
    """:data:`NEWER_DETAIL` translated and filled in."""
    version, plugin, tested = newer_detail()
    return _(NEWER_DETAIL).format(version, NAME, plugin, tested)


def electrum_version():
    """The running Electrum's version text, or ``"?"`` (never raises)."""
    try:
        from electrum.version import ELECTRUM_VERSION
        return str(ELECTRUM_VERSION)
    except Exception:
        return "?"
