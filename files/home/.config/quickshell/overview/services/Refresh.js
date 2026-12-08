// Private, pure refresh policy shared by QML and isolated event tests.
var queries = ["clients", "monitors", "layers", "workspaces", "activeworkspace"];

function queriesForEvent(name) {
    if (/^(openlayer|closelayer)$/.test(name)) return ["layers", "monitors"];
    if (/^(monitoradded(v2)?|monitorremoved|configreloaded)$/.test(name)) return queries.slice();
    if (/^(workspace(v2)?|focusedmon(v2)?|createworkspace(v2)?|destroyworkspace(v2)?|moveworkspace(v2)?|renameworkspace|activespecial(v2)?)$/.test(name))
        return ["clients", "workspaces", "activeworkspace", "monitors"];
    if (/^(openwindow|closewindow|movewindow(v2)?|activewindow(v2)?|changefloatingmode|fullscreen|pin|windowtitle(v2)?|urgent|minimize)$/.test(name))
        return ["clients"];
    // Unknown events may affect geometry; preserve correctness across upgrades.
    return queries.slice();
}

function createScheduler() {
    var dirty = {};
    var running = {};
    return {
        request: function (names) { names.forEach(function (name) { dirty[name] = true; }); },
        take: function () {
            return queries.filter(function (name) {
                if (!dirty[name] || running[name]) return false;
                delete dirty[name];
                running[name] = true;
                return true;
            });
        },
        complete: function (name) { delete running[name]; }
    };
}

function parseResult(query, text, code) {
    if (code !== 0) return null;
    try {
        var value = JSON.parse(text);
        var object = function (item) { return item !== null && typeof item === "object" && !Array.isArray(item); };
        if (query === "layers") return object(value) ? value : null;
        if (query === "activeworkspace") return object(value) && Number.isInteger(value.id) ? value : null;
        if (!Array.isArray(value)) return null;
        if (query === "clients") {
            return value.every(function (item) {
                return object(item) && typeof item.address === "string" && object(item.workspace)
                    && Number.isInteger(item.workspace.id) && Array.isArray(item.size)
                    && item.size.length === 2 && item.size.every(Number.isFinite);
            }) ? value : null;
        }
        return value.every(function (item) { return object(item) && Number.isInteger(item.id); }) ? value : null;
    } catch (_) {
        return null;
    }
}

function workspaceMoveAddresses(window, clients) {
    if (!window || !/^0x[0-9a-f]+$/i.test(window.address)) return [];
    const addresses = [window.address];
    if (!window.xwayland || !window.floating || !/^winboat\.remoteapp\./i.test(window.class) || !(window.pid > 0))
        return addresses;

    const peers = clients.filter(client => client.mapped && !client.hidden && client.xwayland
        && client.floating && client.pid === window.pid && client.class === window.class
        && client.workspace.id === window.workspace.id && /^0x[0-9a-f]+$/i.test(client.address)
        && Array.isArray(client.at) && client.at.length === 2);
    // FreeRDP exports each resize edge and corner as a separate XWayland window.
    function touchesFrame(owner, edge, thickness) {
        const [x, y] = owner.at;
        const [width, height] = owner.size;
        const [left, top] = edge.at;
        const [edgeWidth, edgeHeight] = edge.size;
        // XWayland and the compositor can round the same boundary differently.
        const near = (a, b) => Math.abs(a - b) <= 2;
        const side = edgeWidth === thickness && (near(left + thickness, x) || near(left, x + width));
        const cap = edgeHeight === thickness && (near(top + thickness, y) || near(top, y + height));
        return (side && near(top, y) && near(edgeHeight, height))
            || (cap && near(left, x) && near(edgeWidth, width))
            || (side && cap);
    }

    // The edge width follows the desktop scale, 11 pixels at 100 %. Only a peer
    // that lies on the window's frame gives it, so a small popup cannot.
    const framed = peers.filter(client => client.address !== window.address)
        .map(client => ({client, length: Math.min(client.size[0], client.size[1])}))
        .filter(({client, length}) => length > 0 && length < Math.min(...window.size)
            && touchesFrame(window, client, length))
        .map(({length}) => length);
    if (framed.length === 0) return addresses;
    const thickness = Math.min(...framed);
    const owners = peers.filter(client => client.size.every(length => length > thickness));
    if (!owners.some(client => client.address === window.address)) return addresses;

    const helpers = peers.filter(edge => touchesFrame(window, edge, thickness)
        && owners.filter(owner => touchesFrame(owner, edge, thickness)).length === 1);
    return addresses.concat(helpers.map(edge => edge.address));
}
