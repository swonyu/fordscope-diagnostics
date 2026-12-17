# FordScope

FordScope is a Python diagnostic tool with a command line and a local browser dashboard. An in-process CAN simulator supplies sample module responses, fault codes and sensor values. You can run the demo with Python 3.10 or later and no adapter.

**Only the simulator has been tested.** The hardware integrations, module maps and configuration examples have no real-vehicle validation. Keep vehicle identifiers, reports and backups private.

## Try the simulator

```sh
PYTHONPATH=src python3 -m fordscope scan
PYTHONPATH=src python3 -m fordscope read 0C
PYTHONPATH=src python3 -m fordscope.webapp
```

Choose **Demo (simulator)** and **Connect**, then open **Whole-car scan**.
If the connection list fails to load, reload the page. **Readiness** shows
simulated monitor status. It cannot predict a vehicle inspection result.

Choose **Start live** and wait for a second reading to see the graphs. Use
one or two hex digits per PID, for example `0C,05,0D`. The dashboard samples
each distinct PID once per poll. **Supported PIDs** lets you add another
reading. Editing the list by hand stops polling until you choose **Start live**
again.

If a request runs past the next poll, a message flags the previous values as
potentially stale. A missing value breaks the graph. **Stop** clears it.

Use one dashboard tab per server. The server shares its connection across
clients. A change in the source banner stops polling and clears earlier
results. The banner identifies the backend, so it cannot distinguish two
connections using the same backend. Single PID reads carry no banner.
If another client changes the connection, reconnect here before reading again.

Open **Health report** to see trouble codes and any session statistics. The simulator
keeps the minimum, maximum and average for each sampled numeric PID until
disconnect or reconnect. A failed refresh replaces the old report with an
error. Check the connection and choose **Health report** again to retry.
Stop the local server with Control+C.

See the [design notes](docs/DESIGN.md) for the transport, protocol and service layers.

## What it does

- **Local dashboard.** View a simulated scan, live graphs, session minima and maxima, diagnostic code states, calibration data and a text health report.
- **Generic OBD-II (SAE J1979):** read/clear DTCs (plain-English descriptions + confirmed /
  pending / permanent **state separation**), live data (35 decoded PIDs with units), VIN,
  **calibration IDs + CVN** (Mode 09), **I/M readiness** + a **drive-cycle coach**, **freeze
  frame** (Mode 02), **Mode 06** on-board monitoring test results (named monitor category +
  raw value/limits + pass/fail from the ECU's own limits), whole-car module scan.
- **Ford enhanced (UDS / ISO 14229):** ReadDataByIdentifier across every module, whole-car
  DTC report, bidirectional actuator/routine controls, SecurityAccess seed/key handshake.
- **As-Built coding:** read/decode Ford As-Built blocks, set named features — with
  **backup-before-write, atomic durable backups, read-back verification, and
  one-click restore.**
- **As-Built demo catalog.** Run `asbuilt-features` or open the catalog in the local dashboard.
  Filter eight fictional settings by text or demo module. Try `PANEL` or search for `chime`.
- **Offline checksums and lookup.** Try `asbuilt-lookup 901-01-01` or
  `asbuilt-checksum 901-01-01 1111111111`. The checksum should be `61` in hex.
  Lookup compares a complete line against exact demo values. Partial fields are never guessed.
  A matching checksum proves only arithmetic consistency. Never use a demo value on a vehicle.
  See the [source note](docs/reference/asbuilt_2gfusions_fusion_2gen.md) for the distinction
  between the examples and the historical community reference.
- **Live-data logging:** poll PIDs to timestamped CSV.
- **2016 Ford Fusion S profile:** the **confirmed-tier** module addresses (`--profile fusion2016`).
  The underlying data grades modules `confirmed` / `confirm-on-vehicle` / `plausible`; the profile
  uses only the corroborated `confirmed` tier. Presence of any module is still `NEEDS ON-CAR CHECK`.
- **`preflight` checklist:** first-on-car-session plan printed straight from
  `ford/fusion_2016.py` (so it can't drift from the code) — every module with its real
  confidence tag, the backup-before-write / wired-for-BCM safety gates, and the never-build
  boundary. Static/no-vehicle tier; pairs with the full runbook in
  [`docs/ON_CAR_VERIFICATION.md`](docs/ON_CAR_VERIFICATION.md). Asserts nothing verified.

## Command reference

```bash
# No dependencies for the simulator (Python 3.10+, stdlib only).
PYTHONPATH=src python3 -m fordscope scan            # whole-car scan (simulated demo vehicle)
PYTHONPATH=src python3 -m fordscope dtc             # trouble-code report
PYTHONPATH=src python3 -m fordscope read 0C         # live PID (0C = engine RPM)
PYTHONPATH=src python3 -m fordscope log --pids 0C,05,0D --samples 5   # log to CSV
PYTHONPATH=src python3 -m fordscope features        # list As-Built features (EXAMPLE/UNVERIFIED)
```

Commands: `scan`, `dtc`, `read <pid>`, `vin`, `clear-dtc`, `ports`, `features`, `preflight`,
`asbuilt-features [--module M] [--search S]`, `asbuilt-checksum <block-line> <hex> [--verify]`,
`asbuilt-lookup <block-line> [--line <hex>]`, `read-feature`, `set-feature`, `restore-feature`,
`log`. Global options: `--backend {simulator,slcan,elm327,j2534}`, `--port`,
`--profile {generic,fusion2016}`, `--backup-file`.

### The Mac app (browser UI)
```bash
PYTHONPATH=src python3 -m fordscope.webapp        # opens the UI in your browser
```
Pick **Demo (simulator)** to explore with no hardware, or a real `/dev/cu.*` serial port
(e.g. the Vgate vLinker FS) to run diagnostics on a live vehicle. Packaging it as a
double-clickable `.app` is scaffolded but UNVERIFIED — see [`docs/PACKAGING.md`](docs/PACKAGING.md).

## Real hardware (unvalidated)

Two backends target real adapters — the **wire protocols are tested against a fake serial
port; the live serial path has never touched an adapter** and is labelled accordingly:

```bash
pip install pyserial   # only needed for a live backend
python3 -m fordscope --backend elm327 --port /dev/tty.usbserial-XXXX --profile fusion2016 scan
```

`elm327` = OBDLink EX / ELM327; `slcan` = CANable-class dongle. Live runs print a
`-- LIVE VEHICLE via elm327 :: UNVALIDATED backend (NEEDS ON-CAR CHECK) --` banner.

## Limits

- **No live-vehicle validation exists.** Checks use a simulator and unit tests. Anything confirmable only on a car is labelled `NEEDS ON-CAR CHECK` and never called
  "working."
- **No emissions-defeat coding** (readiness spoof, EGR/DPF delete) and **no anti-theft /
  immobilizer bypass** — out of scope regardless of vehicle ownership.
- **SecurityAccess** is the protocol only; the key algorithm (`key_fn`) is user-supplied.
  FordScope ships and cracks **no** real Ford key.
- **Reflashing** (RequestDownload/TransferData) is the transfer protocol only — no calibration
  files, and deliberately **not exposed in the CLI** (bricking risk).
- **Built-in As-Built features are EXAMPLE/UNVERIFIED** demonstration maps; real coding needs
  verified definitions or FORScan.

## Run the tests

```bash
./run_tests.sh        # the full stdlib-unittest suite (no third-party deps); exit 0 == green
```

The [dashboard tests](tests/dashboard.test.cjs) run separately with Node.js 18 or
later. They execute the embedded script with simulated responses and a manual
clock. No packages, browser, server or adapter are needed.

```sh
node tests/dashboard.test.cjs
```
