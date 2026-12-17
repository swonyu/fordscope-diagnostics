"""Stdlib HTTP server exposing the controller as a JSON API + one embedded page.

No third-party dependencies. ``create_server`` returns a ThreadingHTTPServer bound
to an ephemeral port when ``port=0`` (used by tests); ``run`` serves it and opens
a browser. Real-adapter connection over USB is NEEDS ON-CAR CHECK — the demo
(simulator) path is fully functional here.
"""
from __future__ import annotations

import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

from .controller import FordScopeController, list_ports, NotConnectedError
from ..ford.fusion_2016_asbuilt import SOURCE as ASBUILT_SOURCE
from ..ford.asbuilt_catalog_view import CATALOG_CAVEAT as ASBUILT_CAVEAT

INDEX_HTML = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>FordScope</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
 body{background:#0b0d0e;color:#d6dbdd;font:14px/1.5 -apple-system,Menlo,monospace;margin:0;padding:24px}
 h1{color:#39d353;font-size:20px;margin:0 0 12px;letter-spacing:.5px}
 .banner{padding:8px 12px;border-radius:6px;margin:8px 0;min-height:18px;font-weight:600}
 .banner.sim{background:#3a2f00;color:#ffd166}
 .banner.live{background:#3a0d0d;color:#ff6b6b}
 .row{margin:10px 0;display:flex;gap:8px;flex-wrap:wrap;align-items:center}
 fieldset{border:0;padding:0;margin:0;min-width:0}
 fieldset:disabled button{cursor:wait;opacity:.7}
 button:disabled{cursor:default;color:#a4adb0;border-color:#454c50}
 .scroll{overflow-x:auto}
 select,input,button{background:#15191b;color:#d6dbdd;border:1px solid #2a3033;border-radius:6px;padding:7px 10px;font:inherit}
 button{cursor:pointer;color:#39d353;border-color:#2f5c3a}
 button:hover{background:#1b2320}
 pre{background:#0f1213;border:1px solid #2a3033;border-radius:6px;padding:14px;overflow:auto;white-space:pre-wrap}
 pre:empty{margin:0;padding:0;border:0}
 table{border-collapse:collapse;margin:10px 0}
 td{border:1px solid #2a3033;padding:6px 14px}
 td:last-child{color:#39d353;text-align:right}
 .hint{color:#8b9599;font-size:12px}
 @media(max-width:560px){
  body{padding:12px}
  select,input,button{max-width:100%;box-sizing:border-box;min-height:44px}
  select,input{font-size:16px}
  td{padding:5px}
  pre,.banner,#liveStatus{overflow-wrap:anywhere}
 }
</style></head><body>
<h1>FordScope</h1>
<div class="hint">Native macOS diagnostics over your USB adapter (e.g. Vgate vLinker FS) — no Windows VM.</div>
<div id="banner" class="banner" role="status"></div>
<fieldset id="controls" aria-label="Connection and diagnostics">
<div class="row">
  <select id="port" aria-label="Connection" disabled></select>
  <select id="profile" title="module profile for scans">
    <option value="">Vehicle: Auto</option>
    <option value="fusion2016">2016 Ford Fusion</option>
    <option value="generic">Generic Ford</option>
  </select>
  <button id="connectButton" onclick="connect()" disabled>Connect</button>
  <button onclick="disconnect()">Disconnect</button>
  <span id="portStatus" role="status">Loading connections…</span>
</div>
<div class="row">
  <button onclick="run('/api/scan')">Whole-car scan</button>
  <button onclick="run('/api/dtc')">Trouble codes</button>
  <button onclick="run('/api/vin')">VIN</button>
  <button onclick="showFreeze()">Freeze frame</button>
  <button onclick="showReadiness()">Readiness</button>
  <button onclick="showDriveCycle()">Drive cycle</button>
  <button onclick="showCalibration()">Calibration</button>
  <button onclick="showDtcStates()">DTC states</button>
  <button onclick="showMonitors()">Monitor tests</button>
  <button onclick="showReport()">Health report</button>
  <button onclick="window.location='/api/report.txt'">Download report</button>
  <button onclick="clearDtc()">Clear codes</button>
  <input id="pid" aria-label="PID (hex)" value="0C" size="4"><button onclick="readPid()">Read PID (hex)</button>
</div>
<div class="row">
  <input id="livepids" value="0C,05,0D" size="18" aria-label="Live PIDs" title="comma-separated hex PIDs" oninput="if(liveRun)stopLive('PIDs changed. Choose Start live to refresh.')">
  <button onclick="startLive()">Start live</button>
  <button onclick="stopLive()">Stop</button>
  <button onclick="showSupported()">Supported PIDs</button>
  <input id="logsamples" value="10" size="4" title="samples"><button onclick="downloadLog()">Download log (CSV)</button>
</div>
</fieldset>
<div id="supported" class="row" aria-live="polite"></div>
<div id="liveStatus" role="status"></div>
<div class="scroll"><table id="live" aria-label="Live readings"></table></div>
<pre id="out" aria-live="polite"></pre>
<div class="row">
  <input id="asbuiltModule" size="10" placeholder="module (e.g. PANEL)">
  <input id="asbuiltSearch" size="16" placeholder="search name/key">
  <button onclick="showAsBuiltCatalog()">As-Built catalog (synthetic demo)</button>
</div>
<div id="asbuiltStaticCaveat" class="hint asbuilt-caveat">SYNTHETIC DEMO · UNVERIFIED · NEVER APPLY TO A VEHICLE — reference only, never a live read/write. See the As-Built catalog button for the SOURCE and each feature's module_confidence.</div>
<div id="asbuilt" class="scroll"></div>
<div class="row">
  <input id="asbuiltLookupBlockLine" size="12" placeholder="block-line (e.g. 901-01-01)">
  <input id="asbuiltLookupLine" size="18" placeholder="full line hex (optional, e.g. 111111111161)">
  <button onclick="showAsBuiltLookup()">Decode demo line</button>
</div>
<div id="asbuiltLookupStaticCaveat" class="hint asbuilt-caveat">SYNTHETIC DEMO · UNVERIFIED · NEVER APPLY TO A VEHICLE — reference/checksum-math only, never a live UDS read/write. A VALID checksum means only the trailing byte is self-consistent, NOT that the value is correct for the vehicle (NEEDS ON-CAR CHECK).</div>
<div id="asbuiltLookup" class="scroll"></div>
<script>
const isText = value => typeof value === 'string' && value.trim().length > 0;

async function loadPorts() {
  const select = document.getElementById('port');
  const status = document.getElementById('portStatus');
  const button = document.getElementById('connectButton');
  select.disabled = button.disabled = true;
  try {
    const response = await fetch('/api/ports');
    const data = await response.json();
    if (!response.ok || data.error || !Array.isArray(data.ports) || !data.ports.length || !data.ports.every(isText)) {
      status.textContent = 'No connections available. Reload the page to retry.';
      return;
    }
    select.textContent = '';
    for (const port of data.ports) {
      const option = document.createElement('option');
      option.value = option.textContent = port;
      select.appendChild(option);
    }
    select.disabled = button.disabled = false;
    status.textContent = '';
  } catch {
    status.textContent = 'Could not load connections. Reload the page to retry.';
  }
}

function setBanner(text) {
  const banner = document.getElementById('banner');
  if (banner.textContent === (text || '')) return;
  banner.textContent = text || '';
  banner.className = 'banner' + (text?.includes('LIVE') ? ' live' : (text ? ' sim' : ''));
}

// Reads share one output panel. Each new action supersedes any pending result
// for that panel, including a response whose JSON body is still arriving.
const controls = document.getElementById('controls');
const out = document.getElementById('out');
const supported = document.getElementById('supported');
let outputVersion = 0;
let supportedVersion = 0;
let requestSequence = 0;
let lastConfirmedRead = 0;
// A successful connection or snapshot labels the backend. Progress messages,
// errors and single PID reads do not identify a source.
let sourceBanner = null;

function resetSession() {
  stopLive();
  outputVersion++;
  supportedVersion++;
  out.textContent = '';
  supported.textContent = '';
  sourceBanner = null;
  setBanner('');
}

async function changeConnection(url, options, progress, failure) {
  if (controls.disabled) return;
  controls.disabled = true;
  resetSession();
  setBanner(progress);
  try {
    const response = await fetch(url, options);
    const data = await response.json();
    if (!response.ok || data.error) setBanner(data.error || failure);
    else if (url === '/api/connect') {
      if (isText(data.banner)) sourceBanner = data.banner;
      setBanner(sourceBanner || failure);
    }
    else setBanner(data.ok ? '' : failure);
  } catch {
    setBanner(failure);
  } finally {
    controls.disabled = false;
  }
}

function connect() {
  const port = document.getElementById('port').value;
  if (document.getElementById('connectButton').disabled || !port.trim()) return;
  const profile = document.getElementById('profile').value || null;
  return changeConnection('/api/connect', {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({port, profile})
  }, 'Connecting…', 'Connection failed — is the FordScope app still running?');
}

function disconnect() {
  return changeConnection('/api/disconnect', {method: 'POST'}, 'Disconnecting…',
    'Could not confirm disconnect. The previous connection may still be active.');
}

// Reads in different panels can finish in any order. A slow report can still
// be useful, but it cannot replace a newer banner or disconnect a newer read.
function conflictsWithNewerRead(sequence, response, data) {
  return sequence < lastConfirmedRead && (response.status === 409 ||
    (data?.banner && data.banner !== sourceBanner));
}

function responseError(sequence, response, data, fallback) {
  if (conflictsWithNewerRead(sequence, response, data)) return fallback;
  if (response.status === 409) resetSession();
  if (!response.ok || !data || data.error) return isText(data?.error) ? data.error : fallback;
  if (data.banner != null && !isText(data.banner)) return fallback;
  return '';
}

function confirmRead(sequence, data) {
  if (sequence < lastConfirmedRead) return;
  lastConfirmedRead = sequence;
  if (!data.banner) return;
  if (sourceBanner && data.banner !== sourceBanner) {
    // Another client may have switched backends. Never continue automatic
    // polling on a different source or merge its data into the old graphs.
    resetSession();
    liveStatus.textContent = 'Source changed. Check the connection before starting live readings again.';
  }
  sourceBanner = data.banner;
  setBanner(sourceBanner);
}

async function run(url, format = j => url === '/api/vin' ? j.vin : j.text,
                   failure = 'Could not load results. Check the connection to FordScope.') {
  if (controls.disabled) return;
  const version = ++outputVersion;
  const sequence = ++requestSequence;
  out.textContent = 'Loading…';
  try {
    const response = await fetch(url);
    const data = await response.json();
    if (version !== outputVersion) return;
    const error = responseError(sequence, response, data, failure);
    if (error) { out.textContent = error; return; }
    const result = format(data);
    if (!isText(result)) { out.textContent = failure; return; }
    confirmRead(sequence, data);
    out.textContent = result;
  } catch {
    if (version === outputVersion) out.textContent = failure;
  }
}

function normalizePid(value) {
  const match = isText(value) && value.trim().match(/^(?:0x)?([0-9a-f]{1,2})$/i);
  return match ? match[1].toUpperCase().padStart(2, '0') : null;
}

function validReading(row) {
  return Number.isInteger(row?.pid) && row.pid >= 0 && row.pid <= 255 && isText(row.name)
    && typeof row.unit === 'string' && (row.value === null || Number.isFinite(row.value));
}

function readPid() {
  const pid = normalizePid(document.getElementById('pid').value);
  if (!pid) {
    outputVersion++;
    out.textContent = 'Enter one hexadecimal PID from 00 to FF.';
    return;
  }
  return run('/api/read?pid=' + encodeURIComponent(pid), j => {
    if (!validReading(j) || j.pid !== parseInt(pid, 16)) return '';
    return j.name + ': ' + (j.value === null ? '—' : j.value + ' ' + j.unit);
  });
}

function showReport() {
  return run('/api/report', j => typeof j.report === 'string' && j.report.trim() ? j.report : '',
    'Could not load the health report. Check the connection and choose Health report to retry.');
}

function showReadiness() {
  return run('/api/readiness', j => {
    if (typeof j.ready !== 'boolean' || typeof j.mil_on !== 'boolean' ||
        !Number.isInteger(j.dtc_count) || j.dtc_count < 0 ||
        !Array.isArray(j.not_ready) || !j.not_ready.every(isText)) return '';
    const source = /SIMULAT/i.test(j.banner) ? 'Simulated readiness' : 'Readiness (unvalidated)';
    let s = source + ' — ' + (j.ready && !j.mil_on ? 'READY' : 'NOT READY') + '\n';
    s+='  Check-engine (MIL): '+(j.mil_on?'ON':'off')+'\n';
    s+='  Stored trouble codes: '+j.dtc_count;
    if(j.not_ready && j.not_ready.length) s+='\n  Monitors not complete: '+j.not_ready.join(', ');
    return s;
  });
}

function showFreeze() {
  return run('/api/freeze', j => {
    if (!Array.isArray(j.rows) || !j.rows.every(validReading) || !(j.dtc === null || isText(j.dtc))) return '';
    let s='Freeze frame '+(j.dtc?'(triggered by '+j.dtc+')':'(no stored freeze frame)')+':\n';
    s+=(j.rows||[]).map(x=>'  '+x.name+': '+x.value+' '+x.unit).join('\n');
    return s;
  });
}

function showCalibration() {
  return run('/api/calibration', j => {
    if (![j.calids, j.cvns, j.ecu_names].every(Array.isArray)) return '';
    let s='Calibration IDs: '+((j.calids&&j.calids.length)?j.calids.join(', '):'(none reported)')+'\n';
    s+='CVN: '+((j.cvns&&j.cvns.length)?j.cvns.join(', '):'(none reported)')+'\n';
    s+='ECU names: '+((j.ecu_names&&j.ecu_names.length)?j.ecu_names.join(', '):'(none reported)');
    return s;
  });
}

function showDtcStates() {
  return run('/api/dtc-states', j => {
    return ['confirmed', 'pending', 'permanent'].map(key => {
      const bucket = j[key];
      const heading = key.toUpperCase() + (isText(bucket?.meaning) ? ' — ' + bucket.meaning : '');
      if (bucket?.available !== true || !Array.isArray(bucket.codes) ||
          !bucket.codes.every(item => isText(item?.code))) return heading + '\n  Unavailable';
      const codes = bucket.codes.map(item => '  ' + item.code + ' ' + (item.definition || ''));
      return heading + '\n' + (codes.join('\n') || '  No codes reported');
    }).join('\n\n');
  });
}

function showMonitors() {
  return run('/api/monitor-tests', j => {
    const ms = j.monitors;
    if (!Array.isArray(ms) || !ms.every(m => isText(m?.category) && Array.isArray(m.tests)
        && m.tests.length && m.tests.every(t => typeof t?.passed === 'boolean' && isText(t.tid_hex)
          && [t.value, t.min, t.max].every(Number.isFinite)))) return '';
    let s=ms.length?'Emission monitor self-tests (Mode 06):\n':'No Mode 06 monitor data.';
    ms.forEach(m=>{const pass=m.tests.every(t=>t.passed);
     s+='  '+m.category+': '+(pass?'PASS':'FAIL')+(m.standardized?'':' [OEM-specific MID]')+'\n';
     m.tests.forEach(t=>{s+='    TID '+t.tid_hex+': '+t.value+'  ['+t.min+'..'+t.max+']  '+(t.passed?'ok':'OUT OF RANGE')+'\n';});});
    return s;
  });
}

function showDriveCycle() {
  return run('/api/drive-cycle', j => {
    const tips = j.tips;
    if (!Array.isArray(tips) || !tips.every(t => isText(t?.monitor) && isText(t.guidance))) return '';
    let s=tips.length?'Drive-cycle guidance for not-ready monitors:\n':'No drive-cycle guidance was reported.';
    tips.forEach(t=>{s+='  • '+t.monitor+(t.ford_verified?' [Ford-verified]':' (generic)')+': '+t.guidance+'\n';});
    return s;
  });
}

async function clearDtc() {
  if (!confirm('Clear stored trouble codes? This also resets emissions readiness monitors.')) return;
  const version = ++outputVersion;
  const sequence = ++requestSequence;
  const unknown = 'FordScope could not confirm whether the codes were cleared.';
  out.textContent = 'Waiting for confirmation…';
  try {
    const r = await fetch('/api/clear-dtc', {method: 'POST'});
    const j = await r.json();
    if (version !== outputVersion) return;
    const error = responseError(sequence, r, j, unknown);
    if (!error && j.ok) confirmRead(sequence, j);
    out.textContent = error || (j.ok ? 'Trouble codes cleared.' : unknown);
  } catch {
    if (version === outputVersion) out.textContent = unknown;
  }
}

let liveRun = null;
const liveTable = document.getElementById('live');
const liveStatus = document.getElementById('liveStatus');

function sparkline(values) {
  if (values.length < 2) return '';
  const w = 120, h = 24;
  const min = Math.min(...values);
  const span = Math.max(...values) - min || 1;
  const points = values.map((value, i) => {
    const x = i * w / (values.length - 1);
    const y = h - (value - min) * h / span;
    return x.toFixed(1) + ',' + y.toFixed(1);
  }).join(' ');
  return '<svg class="spark" width="120" height="24" viewBox="0 0 120 24" aria-hidden="true">'
    + '<polyline fill="none" stroke="#c0392b" stroke-width="1.5" points="' + points + '"/></svg>';
}

function liveRow(row, liveHistory) {
  const history = liveHistory.get(row.pid) || [];
  // A gap breaks the line. Zero is a real reading.
  if (row.value === null) history.length = 0;
  else history.push(row.value);
  if (history.length > 40) history.shift();
  liveHistory.set(row.pid, history);
  const reading = row.value == null ? '—' : row.value + ' ' + row.unit;
  return '<tr><td>' + escapeHtml(row.name) + '</td><td>' + escapeHtml(reading)
    + '</td><td>' + sparkline(history) + '</td></tr>';
}

async function pollLive(run) {
  // A queued tick or a late body/error belongs only to the run that started it.
  if (run !== liveRun) return;
  if (run.pending) {
    const message = 'Waiting for a reading. Previous values may be stale. Choose Stop to cancel.';
    if (liveStatus.textContent !== message) liveStatus.textContent = message;
    return;
  }
  run.pending = true;
  const sequence = ++requestSequence;
  try{const r=await fetch('/api/live?pids=' + encodeURIComponent(run.pids), {signal: run.controller.signal});
    const data = await r.json();
    if (run !== liveRun) return;
    if (conflictsWithNewerRead(sequence, r, data)) {
      run.liveHistory.clear();
      liveTable.innerHTML = '';
      liveStatus.textContent = 'Waiting for the next reading…';
      return;
    }
    const error = responseError(sequence, r, data, 'Live readings unavailable.');
    const unseen = new Set(run.pids.split(',').map(pid => parseInt(pid, 16)));
    if (error || !Array.isArray(data.rows) || !data.rows.every(row => validReading(row) && unseen.delete(row.pid))) {
      stopLive(error || 'Live readings unavailable.');
      return;
    }
    confirmRead(sequence, data);
    if (run !== liveRun) return;
    for (const pid of unseen) run.liveHistory.delete(pid);
    liveTable.innerHTML = data.rows.map(row => liveRow(row, run.liveHistory)).join('');
    liveStatus.textContent = data.rows.length ? '' : 'No readings for these PIDs.';
  } catch {
    if (run === liveRun) stopLive('Live polling stopped — lost connection to FordScope.');
  } finally {
    run.pending = false;
  }
}

function selectedPids() {
  const input = document.getElementById('livepids');
  const pids = input.value.split(',').map(normalizePid);
  if (pids.includes(null)) {
    stopLive('Enter one or more hexadecimal PIDs from 00 to FF, separated by commas.');
    return null;
  }
  input.value = [...new Set(pids)].join(',');
  return input.value;
}

function startLive() {
  if (controls.disabled) return;
  stopLive();
  const pids = selectedPids();
  if (!pids) return;
  const run = {
    pids,
    controller: new AbortController(),
    liveHistory: new Map(),
    pending: false,
  };
  liveRun = run;
  liveStatus.textContent = 'Loading readings…';
  run.timer = setInterval(() => pollLive(run), 1000);
  pollLive(run);
}

function stopLive(message = '') {
  if (liveRun) {
    clearInterval(liveRun.timer);
    liveRun.controller.abort();
    liveRun = null;
  }
  liveTable.innerHTML = '';
  liveStatus.textContent = message;
}

function downloadLog(){const pids=selectedPids();if(!pids)return;
 const n=document.getElementById('logsamples').value;
 window.location='/api/log?pids='+encodeURIComponent(pids)+'&samples='+encodeURIComponent(n);}

function addLive(hex) {
  const input = document.getElementById('livepids');
  const current = input.value.trim() ? selectedPids() : '';
  if (current === null || current.split(',').includes(hex)) return;
  input.value = current ? current + ',' + hex : hex;
  if (liveRun) startLive();
}

async function showSupported() {
  if (controls.disabled) return;
  const version = ++supportedVersion;
  const sequence = ++requestSequence;
  const failure = 'Could not load supported PIDs.';
  supported.textContent = 'Loading supported PIDs…';
  try {
    const response = await fetch('/api/supported');
    const data = await response.json();
    if (version !== supportedVersion) return;
    const error = responseError(sequence, response, data, failure);
    if (error) { supported.textContent = error; return; }
    if (!Array.isArray(data.pids) || !data.pids.every(p => normalizePid(p?.hex) &&
        isText(p.name) && typeof p.decodable === 'boolean')) {
      supported.textContent = failure;
      return;
    }
    confirmRead(sequence, data);
    supported.textContent = data.pids.length ? '' : 'No supported PIDs were reported.';
    if (data.pids.some(p => !p.decodable)) supported.textContent = 'Disabled PIDs have no decoder.';
    for (const pid of data.pids) {
      const button = document.createElement('button');
      const hex = normalizePid(pid.hex);
      button.title = pid.decodable ? 'Add to live dashboard' : 'No decoder available';
      button.textContent = hex + ' ' + pid.name;
      button.disabled = !pid.decodable;
      if (pid.decodable) button.onclick = () => addLive(hex);
      supported.appendChild(button);
    }
  } catch {
    if (version === supportedVersion) supported.textContent = failure;
  }
}

function escapeHtml(s){return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');}
async function showAsBuiltCatalog(){
 // Static synthetic demo catalog -- works with NO vehicle connected (no banner,
 // no connect required). Every render, including an empty/no-match result, carries
 // the honesty header + SOURCE provenance so it can never be mistaken for verified
 // or live data; each row shows its own module_confidence.
 const mod=document.getElementById('asbuiltModule').value;
 const search=document.getElementById('asbuiltSearch').value;
 const q=new URLSearchParams();if(mod)q.set('module',mod);if(search)q.set('search',search);
 const d=document.getElementById('asbuilt');
 let j;
 try{const r=await fetch('/api/asbuilt-features?'+q.toString());j=await r.json();}
 catch(e){d.textContent='could not load the As-Built catalog';return;}
 if(j.error){d.textContent=j.error;return;}
 const rows=j.features||[];
 let html='<div class="asbuilt-caveat">'+escapeHtml(j.caveat||'SYNTHETIC DEMO · UNVERIFIED · NEVER APPLY TO A VEHICLE')+'</div>';
 html+='<div class="hint">'+escapeHtml(j.source||'')+'</div>';
 if(!rows.length){html+='<div class="hint">No matching As-Built features.</div>';}
 else{
  html+='<table class="asbuilt-table"><tr><th>Feature</th><th>Module</th><th>Confidence</th><th>Block/line</th><th>Options</th></tr>';
  rows.forEach(f=>{
   const opts=(f.options||[]).map(o=>o[0]+' = '+o[1]).join('; ');
   html+='<tr><td>'+escapeHtml(f.name)+'</td><td>'+escapeHtml(f.module)+' (0x'+f.module_addr.toString(16).toUpperCase()+')</td>'
       +'<td>'+escapeHtml(f.module_confidence)+'</td><td>'+escapeHtml(f.block_line)+'</td><td>'+escapeHtml(opts)+'</td></tr>';});
  html+='</table>';
 }
 d.innerHTML=html;}
async function showAsBuiltLookup(){
 // Reference/checksum-math only -- works with NO vehicle connected (no banner, no
 // connect required): paste a block-line label (e.g. from the synthetic examples) and
 // optionally a full line hex value to also checksum-verify + match it against a
 // known demo option. Every render path below -- match, no-match, INVALID
 // checksum, and the no-line-given case -- keeps the honesty caveat + SOURCE +
 // per-feature module_confidence visible, and escapes every user-derived string
 // into the DOM via escapeHtml so a hostile block_line/line value can never inject
 // markup/script (matches showAsBuiltCatalog()'s XSS discipline).
 const blockLine=document.getElementById('asbuiltLookupBlockLine').value;
 const lineVal=document.getElementById('asbuiltLookupLine').value;
 const d=document.getElementById('asbuiltLookup');
 const q=new URLSearchParams();q.set('block_line',blockLine);if(lineVal)q.set('line',lineVal);
 let j;
 try{const r=await fetch('/api/asbuilt-lookup?'+q.toString());j=await r.json();}
 catch(e){d.textContent='could not load the As-Built line decoder';return;}
 if(j.error){d.textContent=j.error;return;}
 let html='<div class="asbuilt-caveat">'+escapeHtml(j.caveat||'SYNTHETIC DEMO · UNVERIFIED · NEVER APPLY TO A VEHICLE')+'</div>';
 html+='<div class="hint">'+escapeHtml(j.source||'')+'</div>';
 if(j.checksum){
  const verdict=j.checksum.valid?'VALID':'INVALID';
  html+='<div><b>Checksum: '+verdict+'</b> — stored '
      +j.checksum.actual.toString(16).toUpperCase().padStart(2,'0')+', expected '
      +j.checksum.expected.toString(16).toUpperCase().padStart(2,'0')+'</div>';
  html+='<div class="hint">A VALID checksum means only the trailing byte is self-consistent with this label+data -- it does NOT mean the value is correct for the vehicle (NEEDS ON-CAR CHECK).</div>';
 }
 const rows=j.features||[];
 if(!rows.length){
  html+='<div class="hint">No catalog feature recorded at this line — reference only (all catalog settings are fictional).</div>';
 }else{
  html+='<table class="asbuilt-table"><tr><th>Feature</th><th>Module</th><th>Confidence</th><th>Kind</th><th>Bits</th><th>Options</th><th>Matched option</th></tr>';
  rows.forEach(f=>{
   const opts=(f.options||[]).map(o=>o[0]+' = '+o[1]).join('; ');
   let matched;
   if(f.matched_option){matched=escapeHtml(f.matched_option);}
   else if(f.kind==='full_line' && lineVal){matched='not a recognized demo option';}
   else if(f.kind!=='full_line'){matched='not attempted (partial-value kind='+escapeHtml(f.kind)+')';}
   else{matched='(no line value given)';}
   html+='<tr><td>'+escapeHtml(f.name)+'</td><td>'+escapeHtml(f.module)+' (0x'+f.module_addr.toString(16).toUpperCase()+')</td>'
       +'<td>'+escapeHtml(f.module_confidence)+'</td><td>'+escapeHtml(f.kind)+'</td><td>'+escapeHtml(f.bits)+'</td>'
       +'<td>'+escapeHtml(opts)+'</td><td>'+matched+'</td></tr>';});
  html+='</table>';
 }
 d.innerHTML=html;}
loadPorts();
</script></body></html>"""


def _make_handler(controller: FordScopeController):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # keep the console quiet
            pass

        def _json(self, obj, status=200):
            body = json.dumps(obj).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _html(self, html):
            body = html.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _download(self, text, filename, content_type):
            body = text.encode()
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _csv(self, text, filename="fordscope-log.csv"):
            self._download(text, filename, "text/csv")

        def _body_json(self):
            length = int(self.headers.get("Content-Length", 0) or 0)
            if not length:
                return {}
            return json.loads(self.rfile.read(length) or b"{}")

        def do_GET(self):
            u = urlparse(self.path)
            try:
                if u.path == "/":
                    return self._html(INDEX_HTML)
                if u.path == "/api/ports":
                    return self._json({"ports": list_ports()})
                if u.path == "/api/asbuilt-features":
                    # Reference/display-only static catalog -- deliberately does NOT
                    # need a connection (no controller.snapshot()/banner pairing; the
                    # controller method itself never touches self.transport). Blank
                    # query params mean "no filter" (module=None/search=None). The
                    # honesty caveat + SOURCE ride in EVERY response, including an
                    # empty/no-match result, so the JSON itself can never be mistaken
                    # for verified data by any consumer (not just the bundled page).
                    q = parse_qs(u.query)
                    module = (q.get("module", [""])[0] or None)
                    search = (q.get("search", [""])[0] or None)
                    features = controller.asbuilt_features(module=module, search=search)
                    return self._json({
                        "features": features,
                        "caveat": ASBUILT_CAVEAT,
                        "source": ASBUILT_SOURCE,
                    })
                if u.path == "/api/asbuilt-lookup":
                    # Reference/checksum-math only -- like /api/asbuilt-features, this
                    # deliberately does NOT need a connection (the controller method
                    # never touches self.transport or a live UDS DID). A missing/blank
                    # block_line degrades to an empty feature list, not a 500 (the
                    # underlying features_at_block_line() never raises on that). A bad
                    # `line` hex string IS a genuine client error -- it raises ValueError,
                    # caught by the existing outer `except ValueError -> 400` clause
                    # below, same convention as /api/read's bad-hex PID. The honesty
                    # caveat + SOURCE ride in EVERY response, including the empty/
                    # no-match case, exactly like /api/asbuilt-features.
                    q = parse_qs(u.query)
                    block_line = q.get("block_line", [""])[0]
                    line = q.get("line", [""])[0] or None
                    result = controller.asbuilt_lookup(block_line, line=line)
                    return self._json({
                        **result,
                        "caveat": ASBUILT_CAVEAT,
                        "source": ASBUILT_SOURCE,
                    })
                if u.path == "/api/scan":
                    text, banner = controller.snapshot(controller.scan)
                    return self._json({"text": text, "banner": banner})
                if u.path == "/api/dtc":
                    text, banner = controller.snapshot(controller.dtc)
                    return self._json({"text": text, "banner": banner})
                if u.path == "/api/vin":
                    vin, banner = controller.snapshot(controller.vin)
                    return self._json({"vin": vin, "banner": banner})
                if u.path == "/api/read":
                    pid = int(parse_qs(u.query).get("pid", ["0C"])[0], 16)
                    return self._json(controller.read_pid(pid))
                if u.path == "/api/live":
                    pids_str = parse_qs(u.query).get("pids", ["0C,05,0D"])[0]
                    pids = [int(p, 16) for p in pids_str.split(",") if p.strip()]
                    rows, banner = controller.snapshot(lambda: controller.live(pids))
                    return self._json({"rows": rows, "banner": banner})
                if u.path == "/api/supported":
                    pids, banner = controller.snapshot(controller.supported_pids)
                    return self._json({"pids": pids, "banner": banner})
                if u.path == "/api/freeze":
                    fr, banner = controller.snapshot(controller.freeze_frame)
                    return self._json({**fr, "banner": banner})
                if u.path == "/api/readiness":
                    rd, banner = controller.snapshot(controller.readiness)
                    return self._json({**rd, "banner": banner})
                if u.path == "/api/calibration":
                    cal, banner = controller.snapshot(controller.calibration)
                    return self._json({**cal, "banner": banner})
                if u.path == "/api/live-stats":
                    stats, banner = controller.snapshot(controller.live_stats)
                    return self._json({"stats": stats, "banner": banner})
                if u.path == "/api/dtc-states":
                    st, banner = controller.snapshot(controller.dtc_states)
                    return self._json({**st, "banner": banner})
                if u.path == "/api/monitor-tests":
                    monitors, banner = controller.snapshot(controller.monitor_tests)
                    return self._json({"monitors": monitors, "banner": banner})
                if u.path == "/api/drive-cycle":
                    tips, banner = controller.snapshot(controller.drive_cycle_coach)
                    return self._json({"tips": tips, "banner": banner})
                if u.path == "/api/report":
                    report, banner = controller.snapshot(controller.health_report)
                    return self._json({"report": report, "banner": banner})
                if u.path == "/api/report.txt":
                    return self._download(
                        controller.health_report(), "fordscope-health-report.txt", "text/plain"
                    )
                if u.path == "/api/log":
                    q = parse_qs(u.query)
                    pids = [int(p, 16) for p in q.get("pids", ["0C,05,0D"])[0].split(",") if p.strip()]
                    samples = min(int(q.get("samples", ["10"])[0]), 1000)
                    return self._csv(controller.log_csv(pids, samples))
                return self._json({"error": "not found"}, 404)
            except NotConnectedError as exc:
                return self._json({"error": str(exc)}, 409)
            except ValueError as exc:  # bad hex/int query param -> client error
                return self._json({"error": str(exc)}, 400)
            except Exception as exc:
                return self._json({"error": str(exc)}, 500)

        def do_POST(self):
            u = urlparse(self.path)
            try:
                if u.path == "/api/connect":
                    body = self._body_json()
                    banner = controller.connect(body.get("port", ""), profile=body.get("profile"))
                    return self._json({"banner": banner})
                if u.path == "/api/disconnect":
                    controller.disconnect()
                    return self._json({"ok": True})
                if u.path == "/api/clear-dtc":
                    _, banner = controller.snapshot(controller.clear_dtcs)
                    return self._json({"ok": True, "banner": banner})
                return self._json({"error": "not found"}, 404)
            except NotConnectedError as exc:
                return self._json({"error": str(exc)}, 409)
            except Exception as exc:
                return self._json({"error": str(exc)}, 400)

    return Handler


def create_server(controller=None, host="127.0.0.1", port=0) -> ThreadingHTTPServer:
    controller = controller or FordScopeController()
    return ThreadingHTTPServer((host, port), _make_handler(controller))


def run(host="127.0.0.1", port=8737, open_browser=True) -> None:
    try:
        server = create_server(host=host, port=port)
    except OSError as exc:
        # Port already bound -> almost always a second FordScope instance (or the app
        # double-clicked twice). Give a clear, actionable message and exit cleanly rather
        # than dumping an "Address already in use" traceback -- this is the first thing a
        # user sees when they launch the app while one is already running.
        print(
            f"FordScope could not start on {host}:{port} ({exc.strerror or exc}).\n"
            f"It may already be running — open http://{host}:{port}/ in your browser, "
            f"or close the other instance and try again.",
            file=sys.stderr,
        )
        return
    url = f"http://{host}:{server.server_address[1]}/"
    print(f"FordScope web app running at {url}  (Ctrl-C to stop)")
    if open_browser:
        try:
            import webbrowser
            webbrowser.open(url)
        except Exception:
            pass
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.shutdown()
    finally:
        # shutdown() stops the serve loop but does NOT release the listening socket;
        # server_close() does. Without it, each run/Ctrl-C cycle leaks one fd.
        server.server_close()
