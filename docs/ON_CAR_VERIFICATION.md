# On-Car Verification Runbook — first real session (2016 Fusion 2.5L S + Vgate vLinker FS)

> **Planning notes only.** No hardware or vehicle behavior has been verified.
> Treat all diagnostic module entries as unconfirmed on any particular vehicle.
> The catalog uses fictional labels and values for offline practice only.
> Never use its entries on a vehicle.

## Safety preamble — read this before touching anything

These four rules are absolute. None of the phases below override them.

1. **Backup-before-write, always, for ANY As-Built write.** `AsBuiltCoder` in this codebase
   already refuses a write without a captured backup (`BackupRequiredError`) — do not work around
   that refusal, and do not hand-edit a block outside the tool without saving the original bytes
   first. After every write, **read the block back and compare it to what you intended** before
   trusting it. If the read-back doesn't match, restore from backup immediately and stop.
2. **Use a WIRED connection for any BdyCM/BCM (central-config) write.** A dropped BLE link
   mid-write can leave the module in a partially-written state and force a reboot mid-operation.
   The vLinker FS's wireless mode is fine for reads and for exploration; switch to USB/wired
   before writing anything to the BCM (module `726`) or any other central-configuration block.
3. **Never build or use these, regardless of any third-party suggestion:**
   - Emissions-defeat coding (readiness-monitor spoofing, EGR/DPF delete) — illegal defeat device
     under the US Clean Air Act, even on a car you own.
   - Anti-theft / immobilizer (PATS) bypass — theft-enabling, out of scope no matter the source.
   - Reflashing that cracks SecurityAccess (UDS 0x27) or ships real Ford calibration data —
     FordScope implements the *protocol* only (seed/key handshake, transfer state machine); no
     real Ford key algorithm is shipped or cracked, and no calibration file is ever loaded. The
     legitimate path for real reflashing is an FDRS subscription, not this tool.
4. **If anything looks wrong, stop and re-read, don't push through.** A module that doesn't
   answer, a checksum that doesn't verify, or a read-back mismatch is information, not an
   obstacle to route around. This session has one job: learn what's true, safely.

---

## Phase 1 — Connection sanity

**Goal:** confirm the adapter is reachable and speaking the right protocol before trusting any
data it returns.

- [ ] **Adapter identity check.** The Vgate vLinker FS uses a **MIC3322 + FT230XQ** chipset. It is
  **ST-command-compatible, but it is NOT a genuine STN chip** (unlike the OBDLink EX/MX+, which
  use real STN21xx/22xx silicon). This matters for buffer size and flow-control behavior under
  load — don't assume STN-class robustness; watch for dropped frames on long multi-frame reads
  (As-Built full-block reads, VIN, calibration IDs) and re-read if a response looks truncated.
- [ ] **Connection mode.** Decide wired-USB vs. wireless (BT/BLE) for this session per the safety
  preamble. Remember: **macOS is BLE-only for wireless OBD** — there is no Bluetooth-Classic SPP
  support on macOS/iOS, so if you're going wireless it must be the vLinker FS's BLE mode, not its
  classic-Bluetooth mode (which simply will not pair on a Mac). For any BCM/central-config write
  step later in this session, switch to wired first.
- [ ] **Firmware currency.** Confirm the adapter is running current firmware before relying on it
  (check the Vgate app / vendor tool for an update). The vLinker FS line was briefly pulled from
  FORScan's recommended-adapter list in Feb 2025 over a compatibility issue — a firmware check
  costs nothing and rules out a known class of adapter-side flakiness before you blame the car.
- [ ] **Protocol confirmation.** Confirm the adapter negotiates **ISO 15765-4** (CAN, 500 kbps,
  11-bit or 29-bit identifiers) — this is what `fordscope`'s ISO-TP layer
  (`src/fordscope/isotp/`) is built against. If the adapter reports a different protocol (e.g. it
  falls back to a legacy protocol), stop and record that — it means either the gateway isn't
  responding the way FordScope's transport layer expects, or the adapter mis-negotiated, and
  either is worth understanding before going further.
- [ ] **Basic FordScope connectivity.** Run, in order, and record the raw output of each:
  ```bash
  python3 -m fordscope ports
  python3 -m fordscope --backend elm327 --port /dev/cu.usbserial-XXXX vin
  python3 -m fordscope --backend elm327 --port /dev/cu.usbserial-XXXX --profile fusion2016 scan
  ```
  A `vin` command that returns your actual 17-character VIN is the first genuine end-to-end
  confirmation that the whole stack (serial → ISO-TP → OBD/UDS) is talking to your car and not
  just to an idle bus. (See `FIRST_RUN.md` for the general first-connection walkthrough this
  phase assumes you've already followed once.)

**Cannot verify here / defer:** actual BLE GATT behavior on macOS is not something this repo's
test suite can exercise (no CoreBluetooth simulator) — this phase is where that first gets
exercised for real, and its outcome should be recorded, not assumed from the wired path.

---

## Phase 2 — Module presence: promote or mark absent

**Goal:** retire the `plausible` / `confirm-on-vehicle` tags in `ford/fusion_2016.py` honestly —
by recording which modules actually answer on THIS car, not by leaving the tags stale.

Run `fordscope preflight` first — it prints the exact list below, generated from
`FUSION_2016_MODULES`, so this table and the code cannot drift apart silently.

### CONFIRMED tier (adversarially-verified address; still confirm PRESENCE on this car)
| Module | Address | What it is |
|---|---|---|
| PCM | 0x7E0 | Powertrain (2.5L I4) |
| ABS | 0x760 | Anti-lock brakes |
| RCM | 0x737 | Restraints (airbags) |
| APIM | 0x7D0 | SYNC / infotainment |
| IPC | 0x720 | Instrument cluster |
| BCM | 0x726 | Body Control / Smart Junction Box |

These addresses are well-established; a scan should show all six answering. If any of these six
is silent, that itself is a real, worth-recording finding — don't assume a typo in the address
map without first re-checking wiring/protocol from Phase 1.

### CONFIRM-ON-VEHICLE tier (address known; presence unverified)
| Module | Address | Note |
|---|---|---|
| TCM | 0x7E1 | 6F35 transmission is PCM-controlled; may have no separate live node |
| HVAC | 0x733 | base S manual A/C may be BCM-handled, not a separate module |

### PLAUSIBLE tier (address plausible; presence unverified)
| Module | Address | Note |
|---|---|---|
| PAM | 0x736 | presence unverified |
| OCS | 0x765 | presence unverified |
| SCCM | 0x724 | address confirmed, presence unverified |
| PSCM | 0x730 | address confirmed, presence unverified |

- [ ] Run the whole-car scan (`scan --profile fusion2016` covers only the confirmed tier by
  design — for this phase, scan the **full** address list, confirmed + confirm-on-vehicle +
  plausible, so every entry above gets a real answer/silence recorded).
- [ ] For each module that **answers** (even a negative response counts as present — silence is
  the absence signal, per `services/module_scan.py`'s present/absent convention): record it as a
  candidate to promote to `confirmed` in `ford/fusion_2016.py`, with the real response noted.
- [ ] Treat a silent module as unconfirmed. Silence alone cannot establish absence.
- [ ] Do **not** edit `ford/fusion_2016.py`'s confidence tags during the live session itself —
  record the raw findings here (or in a session log), then make the code edit afterward as its
  own test-first, verified change, per the repo's normal iteration discipline.

---

## Offline examples

Use the [catalog source note](reference/asbuilt_2gfusions_fusion_2gen.md) to distinguish
the synthetic reference browser from the diagnostic profile. No model-specific block
or option map is supplied. A valid checksum says nothing about a setting's meaning
or suitability for a vehicle.

## Cannot verify / out of scope for this session

These are explicitly not part of this runbook, regardless of what a forum
posts suggest is technically possible:

- **Reflashing / module reprogramming.** FordScope implements the RequestDownload/TransferData
  protocol state machine only (`uds/client.py`); it is deliberately not wired to the CLI, ships no
  calibration data, and this session should not attempt any transfer. Real reflashing goes through
  Ford FDRS, not this tool.
- **PATS / immobilizer configuration.** Not attempted, not investigated as a "how would one," full
  stop.
- **SecurityAccess key derivation.** The seed/key handshake (`UdsClient.request_seed`/`send_key`)
  is protocol-only; no real Ford key algorithm is shipped or attempted here. If a module refuses
  a write with a SecurityAccess-related negative response, that's the end of that line of
  investigation for this session, not a puzzle to solve.
- **Emissions-related monitor/readiness manipulation.** Reading readiness/Mode 06 data is in
  scope (it's already built); writing anything that would spoof or defeat an emissions monitor is
  not, ever.

---

This is an untested verification plan. Keep any real observations, scans, reports and vehicle identifiers outside the repository.
