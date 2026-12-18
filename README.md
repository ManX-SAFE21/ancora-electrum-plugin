<p><img src="assets/brand/svg/ancora-lockup.svg" alt="àncòra" width="360"></p>

# Àncòra (Electrum plugin)

*Àncora per te, ancòra per loro.*

Àncòra is a plugin for the [Electrum](https://electrum.org) wallet.
It builds pre-signed, time-locked backup transactions, optionally kept by
independent will-executor servers. While you keep refreshing them (your
heartbeat), nothing happens; if you stop, from the date you chose they send
your bitcoin to the people you chose.

Designed by [Safe21](https://safe21.io). Based on
[Bitcoin After Life (BAL)](https://bitcoin-after.life) by Svatantrya — MIT
licence (see [`bal/LICENSE`](bal/LICENSE)). The internal package name is still
`bal`.

This repository contains a **refactored and extended** version of the original
BAL plugin. The logic was reorganized to cleanly separate **business logic** from the
**PyQt GUI**, and new features have been added including a headless CLI,
auto-rebuild on new transactions, OP_RETURN heirs, and configurable calendar
reminders.

## Origin and compatibility

Àncòra is a fork of Bitcoin After Life (BAL, MIT licence), maintained by
Safe21. It keeps using the same will-executors and the same BAL welist.

- Àncòra and the official BAL plugin cannot be installed together in
  Electrum: the plugin keeps the internal name `bal`.
- Releases of this repository are tagged `ancora-vX.Y.Z` (for example
  `ancora-v0.7.0`) so they are not confused with BAL's own versions.

## Repository layout

```
bal/                     the installable Electrum plugin package
├── manifest.json        plugin metadata (Electrum reads this)
├── qt.py                Qt entry-point shim (re-exports Plugin)
├── cmdline.py           CLI entry-point shim (re-exports Plugin)
├── core/                GUI-free logic (importable without Qt)
│   ├── util.py
│   ├── plugin_base.py
│   ├── heirs.py
│   ├── will.py
│   ├── willexecutors.py
│   ├── checkalive.py
│   ├── reminders.py
│   ├── qrtransfer.py       transfer-string codec / QR size presets
│   ├── animated_qr.py      BBQR codec (stdlib-only)
│   └── input_rules.py
├── cli/                 headless command-line layer (no Qt)
│   ├── commands.py      bal_* daemon commands (@plugin_command)
│   ├── controller.py    headless BalController (replicates BalWindow)
│   └── plugin.py        CLI Plugin entry point
├── gui/qt/              PyQt6 presentation layer
│   ├── theme.py         status → color mapping
│   ├── common.py        shared imports / helpers
│   ├── widgets.py       leaf widgets
│   ├── calendar.py      calendar widget
│   ├── dialogs.py       dialog windows
│   ├── lists.py         tree/list views
│   ├── window.py        per-wallet GUI controller
│   ├── window_utils.py  GUI utility helpers
│   └── plugin.py        Plugin (Electrum @hooks → GUI)
├── icons/  wallet_util/  LICENSE  README.md
build_zip.py             builds a clean, zipimport-friendly distribution zip
tests/                   smoke + external-zip regression tests
```

## Requirements

- **Electrum 4.8.3 or later** (the manifest says so: an older Electrum does
  not load the plugin). Tested up to Electrum 4.9.0. From 4.8.3 Electrum updates a plugin ZIP in place;
  before, adding a newer ZIP with another file name left two copies of the
  plugin and loading failed.
  On an Electrum newer than the tested one (the first two numbers, e.g. 4.10) an
  orange box at the top of the Will tab says so (it only warns). If Electrum lacks
  something the plugin needs, a red "Plugin stopped" box appears and nothing is
  built, signed or sent (CHANGELOG #236, #237).
- **PyQt6** (bundled with the Electrum desktop GUI).

## Wallet compatibility

Àncòra supports **standard (single-signature) wallets** and **multisig
wallets**. **Hardware wallets** have not been tested with Àncòra yet, and
**Electrum TrustedCoin (2FA) wallets** are not known to work — see
[`COMPATIBILITY.md`](COMPATIBILITY.md) for the full compatibility matrix and
current status.

The wallet's addresses must start with **`bc1q`** (native segwit). Wallets with Bitcoin
addresses starting with `1` or `3` cannot build a will: an unsigned transaction on those
coins has no transaction id, and every copy would pay a higher miner fee.

## Installation

### Build the distribution archive

```bash
python3 build_zip.py
# -> bal-electrum-plugin.zip  (prints size + SHA-256 for integrity checks)
```

The builder writes a `zipimport`-friendly archive (files only, standard
DEFLATE, deterministic order) to avoid loader errors seen on some Electrum
portable builds. The archive is reproducible: the same sources give the same
SHA-256 on any computer.

Releases are prepared with `make-release.sh` (tests, the ZIP built twice, its
SHA-256, the signature with the SAFE21dev key in
[`SAFE21dev.asc`](SAFE21dev.asc), the `ancora-vX.Y.Z` tag): see the header of
the script.

### Install as an external plugin (zip)

1. Electrum → **Tools → Plugins** → install from file → pick the built zip.
2. Enable **Àncòra (Safe21)** and restart Electrum.
3. (Recommended) verify the downloaded zip's SHA-256 (and, for a release, its
   signature) against the values published with it.

### Update to a new version

1. Electrum → **Tools → Plugins** → install from file → pick the new zip.
   Electrum sees it is the same plugin, replaces the old zip and asks to
   restart.
2. **Restart Electrum.** Until then the old version keeps running.

The heirs, the will and the settings stay in the wallet and in Electrum's
configuration: an update does not touch them.

### Install as an internal plugin

Copy the `bal/` directory into your Electrum installation's
`electrum/plugins/` directory, so that `electrum/plugins/bal/manifest.json`
exists, then enable it from **Tools → Plugins**.

## Transfer a will with QR codes (or audio)

From the will list (**Export → QR Codes**) a will can be exported as a
sequence of QR codes and imported on another device (**Import via QR**). The
export offers All / Valid / Valid-NC filters plus a QR size preset
(150–1800 bytes/frame) and ships the **BBQR** format; the import
flow reviews and sign each transaction
one at a time, then proposes exporting the signed transactions. When
Electrum's `audio_modem` plugin is enabled (optional, requires `amodem` +
PortAudio) Send/Receive audio buttons complement the QR channel. See
[`PLAN_QR_TRANSFER.md`](PLAN_QR_TRANSFER.md) for the transfer wire-format spec.

### Animated-QR format (BBQR)

The export page emits **BBQR** (`B$…`, Coinkite, used by BitKit and Coldcard)
animated-QR sequences. The importer auto-detects each code it sees, so a BAL
export can be imported by any tool that understands BBQR. BBQR frames may
arrive in any order, and duplicates are ignored. The 32 MB message limit
(zlib-bomb guard) bounds untrusted scanner input.

## Command-line / headless usage

BAL can be used without the Qt GUI via Electrum's daemon mode. The CLI layer
exposes `bal_*` commands that replicate the full inheritance cycle.

### Prerequisites

- An **Electrum daemon** running (`electrum daemon -d`)
- A wallet loaded (`electrum load_wallet`)

### Available commands

| Category | Commands |
|----------|----------|
| Settings | `bal_settings_list`, `bal_settings_get`, `bal_settings_set`, `bal_settings_reset` |
| Delivery (per wallet) | `bal_delivery_show`, `bal_delivery_set`, `bal_delivery_form` |
| Inheritance in several deliveries (per wallet) | `bal_instalments_show`, `bal_instalments_set`, `bal_instalments_clear` |
| Heirs | `bal_heirs_list`, `bal_heirs_show`, `bal_heirs_add`, `bal_heirs_update`, `bal_heirs_delete`, `bal_heirs_import`, `bal_heirs_export` |
| Will-Executors | `bal_willexecutors_list`, `bal_willexecutors_show`, `bal_willexecutors_add`, `bal_willexecutors_update`, `bal_willexecutors_select`, `bal_willexecutors_delete`, `bal_willexecutors_ping`, `bal_willexecutors_download`, `bal_willexecutors_import`, `bal_willexecutors_export` |
| Will | `bal_will_status`, `bal_will_check`, `bal_will_prepare`, `bal_will_autorebuild`, `bal_will_sign`, `bal_will_broadcast`, `bal_will_export`, `bal_will_import_merge`, `bal_will_invalidate`, `bal_will_check_executor` |

### Example workflow

```bash
electrum daemon -d
electrum load_wallet
electrum bal_heirs_list
electrum bal_will_prepare
electrum bal_will_sign --password '...'
electrum bal_will_broadcast
electrum stop
```

All commands require a running daemon (Electrum's `plugin_command` enforces
this). Wallet-bound commands (`bal_heirs_*`, `bal_will_*`, etc.) require the
wallet to be loaded first. Signing commands require `--password` for encrypted
wallets. The settings commands (`bal_settings_*`) need no wallet. The
delivery commands (`bal_delivery_*`) work on the loaded wallet: each wallet
keeps its own delivery date and fee rate.

### Syntax

`electrum <command> --help` prints the exact arguments of every command.
The most common forms:

```bash
# Heirs: name, address, amount (satoshis or a percentage)
electrum bal_heirs_add alice tb1q... 50%
electrum bal_heirs_update alice --amount 40%
electrum bal_heirs_delete alice                 # or a JSON array: '["alice","bob"]'

# Will-executors: the URL comes first, the other fields are options
electrum bal_willexecutors_add https://we.example.com --address tb1q... --base_fee 1000
electrum bal_willexecutors_update https://we.example.com --info "My executor"
electrum bal_willexecutors_select https://we.example.com --value false   # deselect
electrum bal_willexecutors_ping --urls '["https://we.example.com"]'

# Delivery date and fee rate of the loaded wallet
electrum bal_delivery_show
electrum bal_delivery_set --date 2029-08-29     # YYYY-MM-DD means 00:00 UTC
electrum bal_delivery_set --fee 50              # sat/vByte, 1 or more
electrum bal_delivery_form period --months 36   # renewable period, N months
electrum bal_delivery_set --months 24           # a new N (period form only)
electrum bal_delivery_set --check_alive_days 30  # Check Alive: 30 days before delivery
electrum bal_delivery_form fixed --date 2029-08-29

# Inheritance in several deliveries (ADVANCED): 2 or 3 delivery dates, shares of the whole estate
electrum bal_instalments_set --example true     # an example table, to change
electrum bal_instalments_set --table '[{"date": "2030-03-01", "shares": {"alice": "20%", "bob": "20%"}}, {"date": "2031-03-01", "shares": {"alice": "30%", "bob": "30%"}}]'
electrum bal_instalments_set --path table.json  # the same JSON in a file
electrum bal_instalments_show
electrum bal_instalments_clear --confirm_earlier true   # one delivery date again

# Plugin settings: key, then value (JSON for object-typed keys)
electrum bal_settings_get bal_user_type
electrum bal_settings_set bal_hide_replaced false
```

The delivery date is a fixed date (`YYYY-MM-DD` or a UNIX timestamp): a
period such as `1y` or `730d` is refused. A date earlier than the will in
force needs `--confirm_earlier true`. A later date is stored; if the will
was already sent, the next `bal_will_prepare` answers `postponed`: the old
will must be invalidated first (on-chain, miner fee). Every heir gets the
delivery date of the will: `--locktime` for a single heir is always
refused (the dates of an inheritance in several deliveries are in its
table, below).

The delivery form: a **fixed date** (the default) or a **period** of N
calendar months (1 to 240) that the Check Alive renews.
`bal_delivery_form period --months N` chooses the period: with no will in
force the delivery date becomes today + N months. `bal_delivery_form fixed`
goes back to a fixed date (`--date`, else the stored date stays). The form
cannot change while a will is in force (signed or sent): the command is
refused with the steps to follow (run `bal_will_invalidate`, sign and
broadcast it, wait until it is confirmed, choose the form, then
`bal_will_prepare`). `bal_delivery_set --months N` changes N of a period:
with a will in force the new N is used at the next renewal (no fee now);
`--date` is refused for the period form and `--months` for a fixed date.
`bal_delivery_show` adds `form`, `period_months`, `period` (N in words),
`period_start` (the day the period started) and `locked` (a will in force:
the form cannot change). The period form is not available with a table
of the deliveries.

`bal_delivery_set --check_alive_days N` sets the Check Alive: the day,
N days before the delivery date (1 to 3650), from which the plugin asks you
to renew. It is stored as `threshold` `-Nd` (shown by `bal_delivery_show`).
It works with both delivery forms and with a will in force: it moves only
the reminder day, never the delivery date, so nothing is invalidated. Out
of the range it is refused and nothing is written.

Inheritance in several deliveries (ADVANCED mode, fixed delivery date):
the heirs receive in 2 or 3 deliveries, on the same dates for every heir, at least
28 days apart. At each date each heir receives a share of the WHOLE
estate; the shares of the whole table add up to exactly 100% (an heir may
have 0% at a date). `bal_instalments_set` writes the table (`--table`
JSON, `--path` a JSON file, or `--example true`: 33%, 33% and 34% split
among the heirs, one year apart); every rule is checked before anything
is written. Delivery 1 is the wallet's delivery date: `bal_delivery_set
--date` moves it, at least 28 days before delivery 2. A change by which
the heirs would receive part of the estate earlier than now needs
`--confirm_earlier true`: a date moved earlier, shares moved to an earlier
delivery, delivery 3 removed, or the table removed
(`bal_instalments_clear --confirm_earlier true`). A later date of a will
already sent needs the paid invalidation at the next `bal_will_prepare`,
as for one date. `bal_instalments_show` shows the
table, the totals and the transactions of the will per delivery (with
three will-executors: 3, 9 and 27); its `deliveries` can be given back
to `bal_instalments_set`. While the table is there the heirs' shares
come from it, not from their amounts. An heir added, removed or renamed
without updating the table stops `bal_will_prepare` until the table is
updated (the heir commands say so in `instalments_note`).
`bal_instalments_clear` goes back to one date, with the heirs' amounts.

In Electrum's window the same table is changed in the window
"Inheritance in several deliveries" (ADVANCED mode): open it with
"Several deliveries" in Build / Edit Your Will, or from Tools in the Will
tab. The deliveries go from left to right, the heirs are the rows; the
window checks the same rules, one problem at a time, and asks before
anything would arrive earlier. While the table is there, the delivery
date in the toolbars reads "10/03/2030 (+2 deliveries)" and is changed
only in that window; an heir renamed in the heir window keeps its shares.

Where the delivery settings are kept: in the wallet file, under the wallet
key `will_settings`. Electrum's global `bal_will_settings` (the key of the
original BAL plugin) is never changed. It is read only once per wallet, the
first time the wallet is opened with this version. `bal_settings_list` no
longer shows it, and `bal_settings_get`, `set` and `reset` on it are
refused with a pointer to `bal_delivery_show` / `bal_delivery_set`.

That first time, the delivery date becomes the date of the wallet's will in
force. Without one, it is the earliest will already sent to the
will-executors and still waiting for its date; else, only when the wallet
already had heirs or a will, the old global setting (when it gives a future
date); else today + 24 months. The fee rate comes from the same will, else
from the old setting, else 20. A period saved by an older version (such as
`1054d`) becomes that fixed date once. `bal_delivery_show` shows where the
date came from (`migrated_from`) and the old value (`legacy_locktime`).

In rare cases the plugin must ask which date to use: a will is prepared
but not yet signed and sent, while the old setting asked for a later date.
Until it is answered, `bal_will_check`, `bal_will_prepare` and
`bal_will_autorebuild` answer `delivery_choice_pending`, and
`bal_will_sign`, `bal_will_broadcast` and `bal_will_invalidate` are
refused. Keep the date of the prepared will with
`bal_delivery_set --keep true` (no fee), or set a later date with
`bal_delivery_set --date YYYY-MM-DD`. If the delivery settings of a wallet
cannot be prepared, the same commands answer
`delivery_settings_unavailable` and nothing is built, signed or sent.

### Results and exit codes

Results are JSON. A command that cannot do its job ends with a message and
exit code 1, for example `bal_will_broadcast` when no will-executor received
the will (the message names each will-executor and the reason, such as
"You are offline."). When only some failed, the JSON result lists them in
`_failed`. `bal_will_autorebuild` answers `rebuilt_not_sent` when the will
was rebuilt and signed but not delivered. `bal_heirs_import` returns the
imported heirs and, in `skipped`, each refused entry with the reason.

## Inheritance safety: anticipate / postpone

A will transaction is signed with a **fixed, immutable locktime** and then
optionally sent to will-executor servers, which are economically incentivised
to broadcast it (they collect fees). Because the locktime is baked into the
signed transaction, simply changing the delivery time later is **not enough**:
the old, already-signed transaction keeps living on the will-executors.

The plugin handles the cases as follows (triggered when you press
**Prepare** on the **WILL** tab):

* **Anticipate** (new delivery time *earlier* than the signed locktime, still
  in the future): a plain **rebuild** — the transactions are re-created with
  the new, earlier locktime. **No on-chain invalidation and no Bitcoin fee**,
  even if the will was already signed/sent: moving the date earlier only makes
  the inheritance available *sooner*, so there is no early-execution risk.
* **Expire** (new delivery time now in the **past**): the will is genuinely
  expired and you are asked to **invalidate** the old transaction on-chain,
  then rebuild.
* **Postpone** (new delivery time *later* than the signed locktime) on a will
  that was already **signed and/or pushed**: the previously committed coins
  must be invalidated on-chain **first**, otherwise a will-executor could
  broadcast the old (earlier-locktime) transaction and execute the inheritance
  *too early*. The plugin detects this by comparing the requested locktime with
  the locktime **frozen inside the signed transaction** (`tx.locktime`), and
  asks you to sign and broadcast an invalidation transaction. After it is
  broadcast, press **Prepare** again to rebuild, re-sign and re-send the new
  (postponed) inheritance. Postponing a will that was *never* signed/sent just
  rebuilds it (no on-chain fee).

## Transaction list: the "Status" column

The Will tab lists the will by versions, with one row per will-executor's
copy under each version. There is no separate "Server" column any more
(CHANGELOG #83): the **Status** column of each copy says where that
will-executor stands, for example whether it confirmed it holds the
transaction. Hovering the cell shows a tooltip with the details. The
statuses and their colours are explained in the
[user manual](docs/manual/README.md#will-tab-the-will-by-versions).

## Testing

Run the tests with the **runtime environment** active (see `HANDOFF.md` §3 for
the two venvs and how to activate them):

```bash
# imports + behavior
QT_QPA_PLATFORM=offscreen python3 tests/smoke_test.py electrum.plugins.bal

# external-zip loading regression (run after build_zip.py)
QT_QPA_PLATFORM=offscreen python3 tests/external_zip_test.py bal-electrum-plugin.zip
```

## ⚠️ Safety

This plugin builds real Bitcoin inheritance transactions with time-locks. Test
on **testnet** or a fund-less wallet first, and review the generated
transactions before broadcasting.

## License

MIT — see [`bal/LICENSE`](bal/LICENSE).
