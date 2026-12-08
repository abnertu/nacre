const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const policy = vm.createContext({});
vm.runInContext(fs.readFileSync(process.argv[2], 'utf8'), policy);
const scheduler = policy.createScheduler();
for (let i = 0; i < 100; i++) scheduler.request(policy.queriesForEvent('activewindowv2'));
const first = Array.from(scheduler.take());
assert.deepEqual(first, ['clients']);
for (let i = 0; i < 100; i++) scheduler.request(policy.queriesForEvent('activewindowv2'));
assert.equal(scheduler.take().length, 0);
scheduler.complete('clients');
assert.deepEqual(Array.from(scheduler.take()), ['clients']);
scheduler.complete('clients');
assert.equal(scheduler.take().length, 0);
for (const event of ['monitoradded', 'monitoraddedv2', 'configreloaded', 'unknown']) {
    scheduler.request(policy.queriesForEvent(event));
    const requested = Array.from(scheduler.take());
    assert.equal(requested.length, 5);
    requested.forEach(name => scheduler.complete(name));
}
const good = [{address: '0x1', workspace: {id: 1}, size: [640, 480]}];
let snapshot = policy.parseResult('clients', JSON.stringify(good), 0);
assert.equal(snapshot[0].workspace.id, 1);
for (const raw of ['', 'private invalid json', '{}', '[null]', '[{"address":"x"}]']) {
    const next = policy.parseResult('clients', raw, 0);
    assert.equal(next, null);
    if (next !== null) snapshot = next;
}
assert.equal(policy.parseResult('clients', JSON.stringify(good), 1), null);
assert.equal(snapshot[0].workspace.id, 1);
good[0].workspace.id = 2;
snapshot = policy.parseResult('clients', JSON.stringify(good), 0);
assert.equal(snapshot[0].workspace.id, 2);
assert.equal(policy.parseResult('activeworkspace', '{"id":"invalid"}', 0), null);
console.log('200 synthetic focus events: 2 client requests, no lost final refresh; invalid results preserve state.');

const main = {
    address: '0x100', class: 'winboat.remoteapp.LINE', pid: 200,
    mapped: true, floating: true, xwayland: true,
    workspace: {id: 9}, at: [100, 200], size: [469, 800],
};
const edge = {...main, address: '0x101', at: [89, 200], size: [11, 800]};
const corner = {...main, address: '0x102', at: [567, 1000], size: [11, 11]};
const dialog = {...main, address: '0x103', at: [89, 201], size: [160, 240]};
const otherProcess = {...edge, address: '0x104', pid: 201};
const otherWorkspace = {...edge, address: '0x105', workspace: {id: 7}};
const hidden = {...edge, address: '0x106', hidden: true};
const windows = [main, edge, corner, dialog, otherProcess, otherWorkspace, hidden];
assert.deepEqual(
    Array.from(policy.workspaceMoveAddresses(main, windows)),
    ['0x100', '0x101', '0x102'],
);
const competingOwner = {...main, address: '0x107'};
assert.deepEqual(
    Array.from(policy.workspaceMoveAddresses(main, [...windows, competingOwner])),
    ['0x100'],
);
assert.deepEqual(Array.from(policy.workspaceMoveAddresses(dialog, windows)), ['0x103']);

// At another desktop scale, FreeRDP exports thicker edges; they move as well.
const scaledEdge = {...main, address: '0x111', at: [84, 200], size: [16, 800]};
const scaledCorner = {...main, address: '0x112', at: [569, 1000], size: [16, 16]};
assert.deepEqual(
    Array.from(policy.workspaceMoveAddresses(main, [main, scaledEdge, scaledCorner, dialog])),
    ['0x100', '0x111', '0x112'],
);
console.log('RemoteApp resize edges move with their window at 11 and 16 pixels.');

// A thin popup of the same app does not change the edge width.
const indicator = {...main, address: '0x113', at: [300, 500], size: [4, 4]};
assert.deepEqual(
    Array.from(policy.workspaceMoveAddresses(main, [main, edge, corner, indicator])),
    ['0x100', '0x101', '0x102'],
);
// Above 300 % scale, the edges are wider than 32 pixels.
const wideEdge = {...main, address: '0x121', at: [64, 200], size: [36, 800]};
const wideCorner = {...main, address: '0x122', at: [569, 1000], size: [36, 36]};
assert.deepEqual(
    Array.from(policy.workspaceMoveAddresses(main, [main, wideEdge, wideCorner])),
    ['0x100', '0x121', '0x122'],
);
console.log('A thin popup and 36-pixel edges keep the edge match.');
