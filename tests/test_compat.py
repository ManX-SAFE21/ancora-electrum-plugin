"""The plugin knows when this Electrum lacks what it needs (#237).

Electrum 4.9.0 removed two functions the plugin used (#235). The plugin went
on without an error, but wrong. ``bal.core.compat`` now looks at what is
really there: :data:`bal.core.compat.REQUIRED` (names and the keyword
arguments the plugin passes) and the attributes of a new ``PartialTxInput``;
:func:`bal.core.compat.missing` lists what this Electrum lacks.

These tests pin the two halves of that:

* on the Electrum we run (4.8.3 and 4.9.0) nothing is missing, and every
  entry of the list resolves (so a wrong entry cannot stop a good Electrum);
* the checker itself sees a missing name, a missing keyword argument, and
  does not take for missing what is only hidden: a decorator that hides the
  signature like 4.9.0's ``profiler``, a constructor that takes ``*args,
  **kwargs`` and passes them to a parent, a NamedTuple (its fields are its
  arguments);
* the plugin's own code no longer calls the two removed functions;
* the check never raises: a bug in it stops the plugin, it does not let it
  run blind.

Nothing here uses a wallet or the network. ``missing`` is cached
(``lru_cache``): every test that changes what it computes clears the cache
before and after, so no other test module sees the change.

Run (standalone or with pytest):
    QT_QPA_PLATFORM=offscreen PYTHONPATH=electrum-src \\
        python3 -m pytest tests/test_compat.py
"""

import ast
import os
import sys
import types
import typing

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), os.pardir))

from bal.core import compat

ROOT = os.path.join(os.path.dirname(__file__), os.pardir, "bal")


@pytest.fixture
def fresh_cache():
    """``missing()`` computed again for the test, and again after it."""
    compat.missing.cache_clear()
    yield
    compat.missing.cache_clear()


@pytest.fixture
def fake_module(monkeypatch):
    """A throw-away module ``bal_fake_electrum`` that ``_resolve`` can import.

    Returns the module; the test puts its classes and functions on it.
    """
    module = types.ModuleType("bal_fake_electrum")
    monkeypatch.setitem(sys.modules, "bal_fake_electrum", module)
    return module


# ------------------------------------------- the Electrum we are running


def test_nothing_is_missing_on_this_electrum(fresh_cache):
    """On the Electrum under test (4.8.3 or 4.9.0) the answer is empty."""
    assert compat.missing() == ()


def test_every_required_entry_resolves():
    """Each name of REQUIRED exists here with its keyword arguments, and a
    new ``PartialTxInput`` has every attribute the plugin reads or writes:
    the list itself is right (a wrong entry would stop a good Electrum)."""
    assert compat._check_required(compat.REQUIRED) == []
    assert compat._check_txin() == []


def test_required_has_no_double_entry():
    """No name twice (two entries for one name would hide a typo)."""
    names = [path for path, _kwargs in compat.REQUIRED]
    assert len(names) == len(set(names))


def test_electrum_version_is_text():
    """The version text of the running Electrum, never an error."""
    assert compat.electrum_version() not in ("", "?")


# ------------------------------------------------- the checker itself


def test_missing_name_is_reported(fake_module):
    """A name Electrum does not have is reported by its full path."""
    fake_module.Thing = type("Thing", (), {"here": lambda self: 1})
    lost = compat._check_required([
        ("bal_fake_electrum.Thing.here", ()),
        ("bal_fake_electrum.Thing.gone", ()),
        ("bal_fake_electrum.Nothing", ()),
        ("bal_no_such_module.f", ()),
    ])
    assert lost == [
        "bal_fake_electrum.Thing.gone",
        "bal_fake_electrum.Nothing",
        "bal_no_such_module.f",
    ]


def test_missing_keyword_argument_is_reported(fake_module):
    """A function that lost a keyword the plugin passes is reported with
    that keyword; one that still has it is not."""

    def add(self, tx, is_new=True):
        """A function with one of the two keywords."""

    fake_module.add = add
    assert compat._check_required([("bal_fake_electrum.add", ("is_new",))]) == []
    lost = compat._check_required(
        [("bal_fake_electrum.add", ("is_new", "allow_unrelated"))])
    assert lost == ["bal_fake_electrum.add(allow_unrelated)"]


def test_signature_hidden_by_a_decorator_is_seen_through(fake_module):
    """Electrum 4.9.0's ``profiler``: ``do_profile(*args, **kw)`` hides the
    real parameters and sets no ``__wrapped__``; the real function is in the
    closure. The keywords it still has are not reported, the lost ones are."""

    def profiler(func):
        """Like electrum.util.profiler: a wrapper with no ``__wrapped__``."""

        def do_profile(*args, **kw_args):
            return func(*args, **kw_args)

        return do_profile

    class Synchronizer:
        """A class whose method is decorated."""

        @profiler
        def add_transaction(self, tx, *, is_new=True, allow_unrelated=False):
            """The real function behind the wrapper."""

    fake_module.Synchronizer = Synchronizer
    assert Synchronizer.add_transaction.__name__ == "do_profile"
    assert not hasattr(Synchronizer.add_transaction, "__wrapped__")
    path = "bal_fake_electrum.Synchronizer.add_transaction"
    assert compat._check_required([(path, ("is_new", "allow_unrelated"))]) == []
    assert compat._check_required([(path, ("is_new", "gone"))]) == [path + "(gone)"]


def test_init_forwarding_to_a_parent_is_seen_through(fake_module):
    """``PartialTxInput.__init__(*args, **kwargs)`` passes everything to
    ``TxInput.__init__``, which names the arguments: they count as there."""

    class Parent:
        """Names the arguments."""

        def __init__(self, *, prevout, nsequence=None):
            self.prevout = prevout

    class Child(Parent):
        """Forwards them."""

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)

    fake_module.Child = Child
    assert compat._check_required([("bal_fake_electrum.Child", ("prevout",))]) == []
    assert compat._check_required(
        [("bal_fake_electrum.Child", ("prevout", "gone"))]
    ) == ["bal_fake_electrum.Child(gone)"]


def test_namedtuple_fields_are_its_arguments(fake_module):
    """``TxOutpoint`` is a NamedTuple: its fields are what can be passed."""

    class Point(typing.NamedTuple):
        """Two fields."""

        txid: bytes
        out_idx: int

    fake_module.Point = Point
    assert compat._check_required(
        [("bal_fake_electrum.Point", ("txid", "out_idx"))]) == []
    assert compat._check_required(
        [("bal_fake_electrum.Point", ("txid", "vout"))]
    ) == ["bal_fake_electrum.Point(vout)"]


def test_unreadable_parameters_count_as_missing(fake_module):
    """A callable whose parameters cannot be read is reported, not trusted."""
    fake_module.thing = 5  # an int has no signature
    assert compat._check_required([("bal_fake_electrum.thing", ("x",))]) == [
        "bal_fake_electrum.thing (parameters unreadable)"]


def test_txin_attribute_that_is_gone_is_reported(monkeypatch):
    """An attribute the plugin writes on a ``PartialTxInput`` that Electrum
    renamed is found."""
    monkeypatch.setattr(compat, "TXIN_ATTRIBUTES",
                        compat.TXIN_ATTRIBUTES + ("a_renamed_field",))
    assert compat._check_txin() == ["PartialTxInput.a_renamed_field"]


def test_missing_lists_a_lost_name(monkeypatch, fresh_cache):
    """``missing()`` puts what the checker found in its answer."""
    monkeypatch.setattr(
        compat, "REQUIRED", compat.REQUIRED + (("electrum.util.no_such_thing", ()),))
    assert compat.missing() == ("electrum.util.no_such_thing",)


# ------------------------------------------------- never raises


def test_missing_never_raises(monkeypatch, fresh_cache):
    """A bug in the check gives a non-empty answer: the plugin stops instead
    of running blind."""

    def boom(required):
        raise RuntimeError("a bug in the check")

    monkeypatch.setattr(compat, "_check_required", boom)
    assert compat.missing() == ("compatibility check failed",)


def test_unresolvable_entry_does_not_raise(monkeypatch, fresh_cache):
    """A path that makes ``getattr`` or the import fail in an odd way is
    reported as missing, not raised."""

    def odd(path):
        raise ValueError("odd")

    monkeypatch.setattr(compat, "_resolve", odd)
    lost = compat.missing()
    assert lost and all(isinstance(x, str) for x in lost)


# ------------------------------------------- the removed functions are gone


def _calls_of_removed_functions():
    """``(file, line, name)`` of each code CALL of a function Electrum 4.9.0
    removed: ``adb.get_transaction(...)`` (``adb.db.get_transaction`` is
    another, existing function) and ``verify_sig_for_txin(...)``. Read with
    ``ast``: comments and docstrings are not code."""
    found = []
    for folder, _dirs, files in os.walk(ROOT):
        for name in files:
            if not name.endswith(".py"):
                continue
            path = os.path.join(folder, name)
            with open(path, encoding="utf-8") as f:
                tree = ast.parse(f.read(), path)
            for node in ast.walk(tree):
                if not (isinstance(node, ast.Call)
                        and isinstance(node.func, ast.Attribute)):
                    continue
                attr, owner = node.func.attr, node.func.value
                owner_name = getattr(owner, "attr", getattr(owner, "id", None))
                if attr == "verify_sig_for_txin" or (
                        attr == "get_transaction" and owner_name == "adb"):
                    found.append((os.path.relpath(path, ROOT), node.lineno, attr))
    return found


def test_plugin_does_not_call_the_removed_functions():
    """No ``adb.get_transaction(`` and no ``verify_sig_for_txin(`` in the
    plugin's code (#235): both are gone from Electrum 4.9.0."""
    assert _calls_of_removed_functions() == []
