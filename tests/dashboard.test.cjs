const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

// Exercise the dashboard shipped in the raw INDEX_HTML string without a server,
// serial port discovery, or a dependency on a JS build tool.
const page = readFileSync(join(__dirname, '../src/fordscope/webapp/server.py'), 'utf8');
const script = page.match(/<script>([\s\S]*?)<\/script>/)[1];
const settled = () => new Promise(resolve => setImmediate(resolve));

function dashboard(loadPorts = async () => ['Demo (simulator)']) {
  const elements = Object.fromEntries(Array.from(page.matchAll(/ id="(\w+)"/g), ([, id]) =>
    [id, { value: '', innerHTML: '', text: '', children: [],
      get textContent() { return this.text; },
      set textContent(value) { this.text = value; this.children = []; },
      appendChild(child) { this.children.push(child); } }]));
  elements.pid.value = '0C';
  elements.livepids.value = '0C,05,0D';
  const requests = [];
  const timers = new Set();
  const ui = vm.createContext({
    document: { getElementById: id => elements[id], createElement: () => ({}) },
    AbortController,
    setInterval(callback) { timers.add(callback); return callback; },
    clearInterval(callback) { timers.delete(callback); },
    fetch(url, options) {
      if (url === '/api/ports') return loadPorts().then(ports => ({ ok: true, json: async () => ({ ports }) }));
      // Even an aborted request can be settled deliberately to test late delivery.
      return new Promise((resolve, reject) => requests.push({
        url, options,
        reply(body, status = 200) {
          resolve({ ok: status >= 200 && status < 300, status, json: async () => body });
        },
        fail() { reject(new Error('simulated connection loss')); },
      }));
    },
  });
  vm.runInContext(script, ui);
  return { ui, elements, requests, timers, tick: () => timers.forEach(callback => callback()) };
}

const sample = (name, value = 20, banner = name) => ({
  banner, rows: [{ pid: 5, name, value, unit: '°C' }],
});

test('a slow response cannot overlap the next poll or reappear after Stop', async () => {
  const { ui, elements, requests, timers, tick } = dashboard();
  elements.livepids.value = '05';
  ui.startLive();
  const [oldTick] = timers;
  tick();
  tick();
  assert.equal(requests.length, 1);
  requests[0].reply(sample('First'));
  await settled();
  tick();
  assert.equal(requests.length, 2);
  assert.match(elements.live.innerHTML, /First/);
  tick();
  assert.match(elements.liveStatus.textContent, /stale/);
  ui.stopLive();
  assert.equal(timers.size, 0);
  assert.equal(requests[1].options.signal.aborted, true);
  oldTick();
  assert.equal(requests.length, 2);
  requests[1].reply(sample('Late'));
  await settled();
  assert.equal(elements.live.innerHTML, '');
  assert.doesNotMatch(elements.banner.textContent, /Late/);
});

test('obsolete success and failure cannot affect the new poll or its graph', async () => {
  const { ui, elements, requests, timers, tick } = dashboard();
  elements.livepids.value = '0C';
  ui.startLive();
  ui.stopLive();
  elements.livepids.value = '05';
  ui.startLive();
  ui.startLive();
  assert.deepEqual(requests.map(r => r.url), ['/api/live?pids=0C', '/api/live?pids=05', '/api/live?pids=05']);
  requests[2].reply(sample('Current'));
  await settled();
  tick();
  requests[0].reply(sample('Old', 900));
  requests[1].fail();
  await settled();
  tick();
  assert.equal(requests.length, 4);
  assert.equal(timers.size, 1);
  assert.match(elements.live.innerHTML, /Current/);
  assert.equal(elements.banner.textContent, 'Current');
  requests[3].reply(sample('Next', 25, 'Current'));
  await settled();
  assert.match(elements.live.innerHTML, /points="0\.0,24\.0 120\.0,0\.0"/);
});

test('a failed live request clears the row, stops polling and permits a fresh start', async () => {
  const { ui, elements, requests, timers, tick } = dashboard();
  ui.startLive();
  requests[0].reply(sample('First'));
  await settled();
  tick();
  requests[1].fail();
  await settled();
  assert.equal(timers.size, 0);
  assert.equal(elements.live.innerHTML, '');
  assert.match(elements.liveStatus.textContent, /lost connection/);
  ui.startLive();
  requests[2].reply({ error: '<invalid PID>' }, 400);
  await settled();
  assert.equal(elements.liveStatus.textContent, '<invalid PID>');
  assert.equal(timers.size, 0);
  ui.startLive();
  requests[3].reply(sample('Recovered', 20, 'First'));
  await settled();
  assert.equal(elements.liveStatus.textContent, '');
  assert.match(elements.live.innerHTML, /Recovered/);
  assert.doesNotMatch(elements.live.innerHTML, /polyline/);
});

test('a failed refresh replaces the previous report and a retry can succeed', async () => {
  const { ui, elements, requests } = dashboard();
  const load = ui.showReport();
  requests[0].reply({ report: 'Previous' });
  await load;
  assert.equal(elements.out.textContent, 'Previous');
  const refresh = ui.showReport();
  assert.doesNotMatch(elements.out.textContent, /Previous/);
  requests[1].fail();
  await refresh;
  assert.match(elements.out.textContent, /could not load.*report/i);
  const invalid = ui.showReport();
  requests[2].reply({ report: 'Invalid', banner: 'Wrong' }, 500);
  await invalid;
  assert.match(elements.out.textContent, /could not load.*report/i);
  assert.notEqual(elements.banner.textContent, 'Wrong');
  const incomplete = ui.showReport();
  requests[3].reply({ banner: 'Incomplete' });
  await incomplete;
  assert.match(elements.out.textContent, /could not load.*report/i);
  const retry = ui.showReport();
  requests[4].reply({ report: 'Fresh' });
  await retry;
  assert.equal(elements.out.textContent, 'Fresh');
});

test('only the latest action can update the shared output and banner', async () => {
  const { ui, elements, requests } = dashboard();
  const first = ui.showReport();
  const second = ui.showReport();
  requests[1].reply({ error: 'Unavailable' }, 500);
  await second;
  requests[0].reply({ report: 'Old', banner: 'Old' });
  await first;
  assert.equal(elements.out.textContent, 'Unavailable');
  assert.notEqual(elements.banner.textContent, 'Old');
  const report = ui.showReport();
  const scan = ui.run('/api/scan');
  requests[3].reply({ text: 'New scan', banner: 'New' });
  await scan;
  requests[2].fail();
  await report;
  assert.equal(elements.out.textContent, 'New scan');
  assert.equal(elements.banner.textContent, 'New');
});

for (const action of ['connect', 'disconnect']) {
  test(action + ' invalidates pending responses before waiting for the connection', async () => {
    const { ui, elements, requests, timers, tick } = dashboard();
    elements.port.value = 'Demo (simulator)';
    ui.startLive();
    requests[0].reply(sample('First'));
    await settled();
    tick();
    const report = ui.showReport();
    const supported = ui.showSupported();
    const changing = ui[action]();
    assert.equal(timers.size, 0);
    assert.equal(elements.live.innerHTML, '');
    assert.equal(elements.out.textContent, '');
    assert.equal(requests[4].url, '/api/' + action);
    assert.equal(requests[4].options.method, 'POST');
    requests[4].reply(action === 'connect' ? { banner: 'Demo' } : { ok: true });
    await changing;
    requests[1].reply(sample('Old'));
    requests[2].reply({ report: 'Old', banner: 'Old' });
    requests[3].reply({ pids: [{ hex: '05', name: 'Old' }], banner: 'Old' });
    await Promise.all([report, supported]);
    assert.equal(elements.live.innerHTML, '');
    assert.equal(elements.out.textContent, '');
    assert.equal(elements.supported.innerHTML, '');
    assert.equal(elements.supported.children.length, 0);
    assert.equal(elements.banner.textContent, action === 'connect' ? 'Demo' : '');
  });
}

test('a late disconnect error for replaced PIDs cannot reset the active selection', async () => {
  const { ui, elements, requests, timers, tick } = dashboard();
  elements.livepids.value = '05';
  ui.startLive();
  ui.addLive('0D');
  assert.deepEqual(requests.map(r => r.url), ['/api/live?pids=05', '/api/live?pids=05%2C0D']);
  requests[1].reply(sample('Current'));
  requests[0].reply({ error: 'Disconnected' }, 409);
  await settled();
  assert.match(elements.live.innerHTML, /Current/);
  assert.equal(timers.size, 1);
  tick();
  requests[2].reply({ error: 'Disconnected' }, 409);
  await settled();
  assert.equal(elements.live.innerHTML, '');
  assert.equal(elements.banner.textContent, '');
  assert.equal(elements.liveStatus.textContent, 'Disconnected');
  assert.equal(timers.size, 0);
});

test('Stop also invalidates a response still waiting for its JSON body', async () => {
  const { ui, elements, requests } = dashboard();
  let finish;
  const body = new Promise(resolve => { finish = resolve; });
  ui.startLive();
  requests[0].reply(body);
  await settled();
  ui.stopLive();
  finish(sample('Stale'));
  await settled();
  assert.equal(elements.live.innerHTML, '');
  assert.equal(elements.banner.textContent, '');
  assert.equal(elements.liveStatus.textContent, '');
});

test('Connect stays disabled while ports load and after failure or an empty list', async () => {
  for (const load of [async () => [], async () => { throw new Error('offline'); }]) {
    const { ui, elements, requests } = dashboard(load);
    ui.connect();
    assert.equal(requests.length, 0);
    assert.equal(elements.connectButton.disabled, true);
    await settled();
    assert.equal(elements.connectButton.disabled, true);
    assert.match(elements.portStatus.textContent, /reload/i);
    ui.connect();
    assert.equal(requests.length, 0);
  }
});

test('invalid input never falls back to the default PID and duplicates are sampled once', async () => {
  const { ui, elements, requests, timers } = dashboard();
  for (const value of ['', ' , ', 'zz', '100', '05,', '-1']) {
    elements.pid.value = elements.livepids.value = value;
    ui.readPid();
    ui.startLive();
    assert.match(elements.out.textContent, /hexadecimal/);
    assert.match(elements.liveStatus.textContent, /hexadecimal/);
  }
  assert.equal(requests.length, 0);
  assert.equal(timers.size, 0);
  elements.livepids.value = '0c, C, 0x05,05';
  ui.addLive('0C');
  ui.startLive();
  assert.equal(requests[0].url, '/api/live?pids=0C%2C05');
  requests[0].reply(sample('Current'));
  await settled();
  assert.equal(elements.liveStatus.textContent, '');
});

test('the PID picker handles unavailable, empty and undecodable results', async () => {
  const { ui, elements, requests } = dashboard();
  const failed = ui.showSupported();
  requests[0].fail();
  await failed;
  assert.match(elements.supported.textContent, /could not load/i);
  const empty = ui.showSupported();
  requests[1].reply({ pids: [] });
  await empty;
  assert.match(elements.supported.textContent, /no supported/i);
  const loaded = ui.showSupported();
  requests[2].reply({ pids: [{ hex: 'EE', name: 'PID EE', decodable: false }] });
  await loaded;
  assert.equal(elements.supported.children[0].disabled, true);
});

test('missing readings break the graph while zero remains a real sample', async () => {
  const { ui, elements, requests, tick } = dashboard();
  ui.startLive();
  for (const value of [20, null, 0, 10]) {
    requests.at(-1).reply(sample('Coolant', value));
    await settled();
    if (value === 0) {
      assert.match(elements.live.innerHTML, /0 °C/);
      assert.doesNotMatch(elements.live.innerHTML, /polyline/);
    }
    tick();
  }
  assert.match(elements.live.innerHTML, /points="0\.0,24\.0 120\.0,0\.0"/);
});

test('older reads across panels cannot replace a current banner or reset polling', async () => {
  for (const status of [200, 409]) {
    const { ui, elements, requests, timers } = dashboard();
    const report = ui.showReport();
    ui.startLive();
    requests[1].reply(sample('Current'));
    await settled();
    requests[0].reply(status === 200 ? { report: 'Obsolete', banner: 'Old' } : { error: 'Disconnected' }, status);
    await report;
    assert.equal(elements.banner.textContent, 'Current');
    assert.match(elements.live.innerHTML, /Current/);
    assert.doesNotMatch(elements.out.textContent, /Obsolete|Disconnected/);
    assert.equal(timers.size, 1);
  }
});

test('a stale poll cannot erase a later report and the next tick can recover', async () => {
  const { ui, elements, requests, timers, tick } = dashboard();
  ui.startLive();
  const report = ui.showReport();
  requests[1].reply({ report: 'Current report', banner: 'Demo' });
  await report;
  requests[0].reply({ error: 'Disconnected' }, 409);
  await settled();
  assert.equal(elements.out.textContent, 'Current report');
  assert.equal(elements.banner.textContent, 'Demo');
  assert.equal(timers.size, 1);
  tick();
  requests[2].reply(sample('Demo'));
  await settled();
  assert.match(elements.live.innerHTML, /20 °C/);
  assert.equal(elements.liveStatus.textContent, '');
});

test('a slow report with a matching banner can finish while polling', async () => {
  const { ui, elements, requests } = dashboard();
  const report = ui.showReport();
  ui.startLive();
  requests[1].reply(sample('Demo'));
  await settled();
  requests[0].reply({ report: 'Complete report', banner: 'Demo' });
  await report;
  assert.equal(elements.out.textContent, 'Complete report');
  assert.match(elements.live.innerHTML, /20 °C/);
});

test('a live source change clears prior results and needs a deliberate restart', async () => {
  const { ui, elements, requests, timers, tick } = dashboard();
  const picker = ui.showSupported();
  requests[0].reply({ banner: 'Source A', pids: [{ hex: '05', name: 'Coolant', decodable: true }] });
  await picker;
  const report = ui.showReport();
  requests[1].reply({ report: 'First report', banner: 'Source A' });
  await report;
  ui.startLive();
  requests[2].reply(sample('Coolant', 12, 'Source A'));
  await settled();
  tick();
  requests[3].reply(sample('Coolant', 14, 'Source A'));
  await settled();
  assert.match(elements.live.innerHTML, /polyline/);
  assert.equal(elements.out.textContent, 'First report');
  assert.equal(elements.supported.children.length, 1);
  tick();
  requests[4].reply(sample('Coolant', 18, 'Source B'));
  await settled();
  assert.equal(elements.banner.textContent, 'Source B');
  assert.match(elements.liveStatus.textContent, /source changed/i);
  assert.equal(elements.out.textContent, '');
  assert.equal(elements.supported.children.length, 0);
  assert.equal(elements.live.innerHTML, '');
  assert.equal(timers.size, 0);
  ui.startLive();
  requests[5].reply(sample('Coolant', 21, 'Source B'));
  await settled();
  assert.match(elements.live.innerHTML, /21 °C/);
  assert.doesNotMatch(elements.live.innerHTML, /polyline/);
});

test('a new source invalidates pending replies, including an unlabelled PID read', async () => {
  const { ui, elements, requests, timers } = dashboard();
  const initial = ui.showReport();
  requests[0].reply({ report: 'Old', banner: 'Source A' });
  await initial;
  const pid = ui.readPid();
  const picker = ui.showSupported();
  ui.startLive();
  requests[3].reply(sample('Coolant', 12, 'Source B'));
  await settled();
  requests[1].reply({ pid: 12, name: 'RPM', value: 700, unit: 'rpm' });
  requests[2].reply({ pids: [{ hex: '05', name: 'Coolant', decodable: true }], banner: 'Source A' });
  await Promise.all([pid, picker]);
  assert.equal(elements.banner.textContent, 'Source B');
  assert.equal(elements.out.textContent, '');
  assert.equal(elements.supported.textContent, '');
  assert.equal(elements.supported.children.length, 0);
  assert.equal(timers.size, 0);
});

test('a failed or unlabelled read preserves polling, a valid new source retires it', async () => {
  const { ui, elements, requests, timers, tick } = dashboard();
  ui.startLive();
  requests[0].reply(sample('Coolant', 12, 'Source A'));
  await settled();
  const single = ui.readPid();
  requests[1].reply({ pid: 12, name: 'RPM', value: 700, unit: 'rpm' });
  await single;
  const failed = ui.showReport();
  requests[2].reply({ error: 'Unavailable', banner: 'Other' }, 500);
  await failed;
  assert.equal(elements.banner.textContent, 'Source A');
  assert.match(elements.live.innerHTML, /12 °C/);
  assert.equal(timers.size, 1);
  tick();
  const report = ui.showReport();
  requests[4].reply({ report: 'New report', banner: 'Source B' });
  await report;
  requests[3].reply(sample('Coolant', 15, 'Source A'));
  await settled();
  assert.equal(elements.banner.textContent, 'Source B');
  assert.equal(elements.out.textContent, 'New report');
  assert.equal(elements.live.innerHTML, '');
  assert.equal(timers.size, 0);
});

test('unavailable DTC states differ from an empty result and readiness identifies simulated data', async () => {
  const { ui, elements, requests } = dashboard();
  const states = ui.showDtcStates();
  requests[0].reply({
    confirmed: { available: true, codes: [] },
    pending: { available: false, codes: [] },
  });
  await states;
  assert.match(elements.out.textContent, /CONFIRMED\s+No codes reported/);
  assert.match(elements.out.textContent, /PENDING\s+Unavailable/);
  const readiness = ui.showReadiness();
  requests[1].reply({ banner: 'SIMULATED VEHICLE', ready: true, mil_on: false, dtc_count: 0, not_ready: [] });
  await readiness;
  assert.match(elements.out.textContent, /Simulated readiness.*READY/);
  assert.doesNotMatch(elements.out.textContent, /inspection|PASS|FAIL/);
});

test('incomplete successful responses cannot create readings or a readiness verdict', async () => {
  const { ui, elements, requests, timers } = dashboard();
  for (const action of [ui.showReadiness, ui.readPid, ui.showMonitors, () => ui.run('/api/vin')]) {
    const pending = action();
    requests.at(-1).reply({});
    await pending;
    assert.match(elements.out.textContent, /could not load/i);
  }
  ui.startLive();
  requests.at(-1).reply({ rows: [{}] });
  await settled();
  assert.equal(timers.size, 0);
  assert.equal(elements.live.innerHTML, '');
  assert.match(elements.liveStatus.textContent, /unavailable/i);
});
