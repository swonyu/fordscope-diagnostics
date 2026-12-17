# FordScope

FordScope is a Python diagnostic tool with a command line and a local browser dashboard. An in-process CAN simulator supplies sample module responses, fault codes and sensor values. You can run the demo with Python 3.10 or later and no adapter.

**No vehicle or adapter has been used to validate these results.** Tests use the simulator and scripted replies. Keep vehicle identifiers, reports, CSV files and backups private.

## Try the simulator

Run these two commands from the repository root. They use the Python standard library and start a fresh simulation each time.

```sh
PYTHONPATH=src python3 -m fordscope scan
PYTHONPATH=src python3 -m fordscope read 0C
```

The scan should say `SIMULATED VEHICLE` and list PCM, BCM and ABS as `[OK]`. **APIM** should say `not present`. The [demo](src/fordscope/cli.py#L182-L201) deliberately leaves that address silent. A module that replies to decline every identification request still counts as present. The [scanner](src/fordscope/services/module_scan.py#L58-L80) makes that distinction and the [module tests](tests/test_module_scan.py#L50-L62) cover both cases.

The second command prints `Engine RPM: 1000.0 rpm`. The sample response contains the bytes `0F A0`. The [PID decoder](src/fordscope/obd/pids.py#L14-L20) reads them as 4,000 and divides by four. The [decoder tests](tests/test_obd.py#L135-L137) also check that a single byte is rejected for RPM.

If Python reports `No module named fordscope`, check that the current directory contains `src/fordscope` and keep `PYTHONPATH=src` on the same line as the command.

### Explore the dashboard

To keep readings from the same session, open the local dashboard.

```sh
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
The [dashboard tests](tests/dashboard.test.cjs#L48-L72) deliver a late reply after
**Stop** and check that the graph stays empty.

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

- The local dashboard shows live graphs, session statistics, calibration data and a text health report.
- The generic OBD-II layer (SAE J1979) reads and clears trouble codes and separates confirmed, pending and permanent codes. It includes 35 PID decoders with units. The simulator supplies a subset, including RPM, coolant temperature and speed. Other examples cover VIN, readiness, a drive-cycle coach, freeze frames (Mode 02), monitor results and limits (Mode 06), calibration IDs and CVN (Mode 09).
- Ford enhanced diagnostics (UDS / ISO 14229) include module identification, trouble code reports, actuator and routine controls and the SecurityAccess handshake.
- The [As-Built code](src/fordscope/ford/asbuilt.py) backs up the original block and checks changes by reading the result back. The CLI restricts `set-feature` and `restore-feature` to the simulator. Backups stay in memory by default. A separate CLI invocation needs a saved backup file to restore a block.
- **As-Built demo catalog.** Run `asbuilt-features` or open the catalog in the local dashboard.
  Filter eight fictional settings by text or demo module. Try `PANEL` or search for `chime`.
- **Offline checksums and lookup.** Try `asbuilt-lookup 901-01-01` or
  `asbuilt-checksum 901-01-01 1111111111`. The checksum should be `61` in hex.
  Lookup compares a complete line against exact demo values. Partial fields are never guessed.
  A matching checksum proves only arithmetic consistency. Never use a demo value on a vehicle.
  See the [source note](docs/reference/asbuilt_2gfusions_fusion_2gen.md) for the distinction
  between the examples and the historical community reference.
- The `log` command samples PIDs and prints timestamped CSV after the simulator banner.
- The [2016 Ford Fusion S profile](src/fordscope/ford/fusion_2016.py) grades module addresses as `confirmed`, `confirm-on-vehicle` or `plausible`. The profile uses only the first tier. Even a `confirmed` address tells you nothing about whether that module is present on a specific vehicle. The `preflight` command prints a static checklist. See [the verification notes](docs/ON_CAR_VERIFICATION.md) for the remaining gaps.

## Command reference

These examples use the default simulator.

```bash
PYTHONPATH=src python3 -m fordscope dtc
PYTHONPATH=src python3 -m fordscope log --pids 0C,05,0D --samples 5
PYTHONPATH=src python3 -m fordscope features
PYTHONPATH=src python3 -m fordscope read-feature double_honk
```

- `scan` lists the modules that answered and any silent addresses. `vin` prints the demo identifier.
- `dtc` reports trouble codes by module. Look for `P0143` under PCM. `clear-dtc` clears stored codes in the current simulation. A new command starts a fresh simulation.
- `read <pid>` returns one sensor value. `log` samples several. The example prints five rows of RPM, coolant temperature and speed.
- `features` lists the example keys. `read-feature <key>` shows the current setting. Expect `off` for `double_honk`. `set-feature <key> <option>` previews a change by default. `restore-feature <key>` requires a saved backup.
- `asbuilt-features`, `asbuilt-lookup` and `asbuilt-checksum` work with the separate fictional catalog described above.
- `preflight` prints the static checklist. `ports` lists candidate serial ports on the Mac. Neither is needed for the demo.

For the full command list and global options, run `PYTHONPATH=src python3 -m fordscope -h`. Add `-h` after a command name for its arguments. For example, `PYTHONPATH=src python3 -m fordscope log -h` lists the sampling, timing and file options.

### The Mac app (browser UI)

The [dashboard server](src/fordscope/webapp/server.py) prints its address and asks the browser to open it. If a tab does not appear, open the printed address. The default is `http://127.0.0.1:8737/`. The [Mac app packaging](docs/PACKAGING.md) remains unverified.

## Real hardware (unvalidated)

The CLI also has [ELM327](src/fordscope/transport/elm327.py), [SLCAN](src/fordscope/transport/slcan.py) and [J2534](src/fordscope/transport/j2534.py) backends. Tests supply fake serial ports or a scripted pass-through library. The live paths, module maps and example settings remain unvalidated.

This warning identifies the ELM327 backend. The simulator examples above should display `SIMULATED VEHICLE` on a scan.

```text
-- LIVE VEHICLE via elm327 :: UNVALIDATED backend (NEEDS ON-CAR CHECK) --
```

## Limits

- `NEEDS ON-CAR CHECK` marks behavior the simulator cannot validate. Built-in As-Built maps are demonstration data.
- Emissions defeat and anti-theft or immobilizer bypass are outside the project scope.
- SecurityAccess implements the protocol only. The project includes no Ford key algorithm or calibration files. The reflashing protocol is absent from the CLI.

## Run the tests

The first command runs five simulated scan tests. The second runs the full Python suite, including [HTTP tests](tests/test_webapp.py) that start a temporary loopback server.

```sh
PYTHONPATH=src:tests python3 -m unittest test_module_scan.WholeCarScanTests test_module_scan.MidTransferFaultTests
./run_tests.sh
```

The [dashboard tests](tests/dashboard.test.cjs) run separately with Node.js 18 or
later. They execute the embedded script with simulated responses and a manual
clock. No packages, browser, server or adapter are needed.

```sh
node tests/dashboard.test.cjs
```
