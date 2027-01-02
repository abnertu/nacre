// The client of the protocol against a scripted assistant.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

const acp = vm.createContext({});
vm.runInContext(fs.readFileSync(process.argv[2], "utf8"), acp);

const SESSION = "panel:1";
const OPTIONS = [
  { optionId: "yes", name: "Allow once", kind: "allow_once" },
  { optionId: "no", name: "Reject", kind: "reject_once" },
];

// A client with the lines that it sent and the events that it reported.
function start() {
  const peer = { sent: [], events: [], limit: 0, connects: 0, disconnects: 0 };
  peer.client = acp.client({
    connect: () => peer.connects++,
    disconnect: () => peer.disconnects++,
    write: (line) => {
      assert.equal(line.indexOf("\n"), line.length - 1);
      peer.sent.push(JSON.parse(line));
    },
    wait: (milliseconds) => {
      peer.limit = milliseconds;
    },
    say: (key) => key,
    event: (name, data) => peer.events.push({ name, ...data }),
  });
  peer.line = (line) => peer.client.receive(new Uint8Array(Buffer.from(`${line}\n`)));
  peer.send = (message) => peer.line(JSON.stringify({ jsonrpc: "2.0", ...message }));
  peer.update = (update) =>
    peer.send({ method: "session/update", params: { sessionId: SESSION, update } });
  peer.last = () => peer.sent.at(-1);
  peer.reply = (result) => peer.send({ id: peer.last().id, result });
  peer.of = (name) => peer.events.filter((event) => event.name === name);

  return peer;
}

function greet(peer) {
  peer.client.connected();
  peer.reply({ protocolVersion: 1 });
  peer.reply({ sessionId: SESSION });
}

// A client whose turn is open.
function asked(text = "question") {
  const peer = start();
  peer.client.ask(text);
  greet(peer);

  return peer;
}

function requestPermission(peer, more = {}) {
  peer.send({
    id: 1,
    method: "session/request_permission",
    params: {
      sessionId: SESSION,
      toolCall: { toolCallId: "r:1", title: "delete_task", rawInput: { task: "Report" } },
      options: OPTIONS,
      _meta: { "premura/timeoutSeconds": 600 },
      ...more,
    },
  });
}

const CANCELLED = { outcome: { outcome: "cancelled" } };

const tests = {
  "a question opens one session and one turn at a time"() {
    const peer = asked();
    assert.deepEqual(
      peer.sent.map((message) => message.method),
      ["initialize", "session/new", "session/prompt"],
    );
    assert.deepEqual(peer.sent[1].params, { cwd: "/", mcpServers: [] });
    assert.equal(peer.client.ask("second"), false);
    peer.update({
      sessionUpdate: "agent_message_chunk",
      messageId: "m",
      content: { type: "text", text: "reply" },
    });
    peer.reply({ stopReason: "end_turn" });
    assert.equal(peer.of("text")[0].text, "reply");
    assert.equal(peer.of("finished")[0].state, "end_turn");

    peer.client.ask("second");
    assert.equal(peer.connects, 1);
    assert.equal(peer.last().params.prompt[0].text, "second");
  },

  "a lost turn is an error, and the next question connects again"() {
    const peer = asked();
    peer.client.lost();
    // Quickshell reports one loss twice.
    peer.client.lost();
    assert.equal(peer.of("finished").length, 1);
    assert.equal(peer.of("finished")[0].state, "error");
    assert.equal(peer.of("finished")[0].text, "lost");

    peer.client.ask("again");
    greet(peer);
    assert.equal(peer.connects, 2);
    assert.equal(peer.last().params.prompt[0].text, "again");
  },

  "a loss between two turns shows nothing"() {
    const peer = asked();
    peer.reply({ stopReason: "end_turn" });
    const before = peer.events.length;
    peer.client.lost();
    assert.equal(peer.events.length, before);
  },

  "a refused connection gives the question back"() {
    const peer = start();
    peer.client.ask("kept");
    peer.client.lost();
    const [finished] = peer.of("finished");
    assert.equal(finished.state, "error");
    assert.equal(finished.sent, false);
    assert.equal(finished.question, "kept");
  },

  "the start has a time limit, and a turn has none"() {
    const peer = start();
    peer.client.ask("question");
    assert.equal(peer.limit, 10000);
    peer.client.connected();
    peer.client.expired();
    assert.equal(peer.disconnects, 1);
    assert.equal(peer.of("finished")[0].state, "error");

    assert.equal(asked().limit, 0);
  },

  "a cancel without an answer closes the connection after its limit"() {
    const peer = asked();
    peer.client.cancel();
    assert.equal(peer.last().method, "session/cancel");
    assert.equal(peer.limit, 10000);
    assert.equal(peer.of("finished").length, 0);
    peer.client.expired();
    assert.equal(peer.disconnects, 1);
    assert.equal(peer.of("finished")[0].state, "error");
  },

  "a cancel before the question leaves sends nothing"() {
    const peer = start();
    peer.client.ask("question");
    peer.client.cancel();
    assert.equal(peer.sent.length, 0);
    assert.equal(peer.disconnects, 1);
    assert.equal(peer.of("finished")[0].state, "cancelled");
  },

  "a question over the size of a line is not sent"() {
    // Three bytes each in UTF-8, and under the limit as characters.
    const peer = asked("長".repeat(400000));
    assert.equal(peer.last().method, "session/new");
    assert.equal(peer.of("finished")[0].state, "error");
    assert.equal(peer.of("finished")[0].sent, false);
    assert.equal(peer.disconnects, 0);

    peer.client.ask("short");
    assert.equal(peer.last().method, "session/prompt");
  },

  "only the choice of a person allows a tool"() {
    for (const [kind, optionId] of [
      ["allow_once", "yes"],
      ["reject_once", "no"],
    ]) {
      const peer = asked();
      requestPermission(peer);
      assert.equal(peer.last().method, "session/prompt");
      assert.deepEqual(JSON.parse(peer.of("permission")[0].input), { task: "Report" });
      peer.client.answer(kind);
      assert.equal(peer.last().id, 1);
      assert.deepEqual(peer.last().result, { outcome: { outcome: "selected", optionId } });
      // A second press decides nothing.
      const count = peer.sent.length;
      peer.client.answer("allow_once");
      assert.equal(peer.sent.length, count);
    }
  },

  "a request shows each number as the tool gets it"() {
    const peer = asked();
    const input = `{
  "amount": 12345678901234567890,
  "rate": [
    1.0,
    -2e-400
  ],
  "text": "5 \\" 6 \\ue000 \ue001"
}`;
    const params = {
      sessionId: SESSION,
      options: OPTIONS,
      toolCall: { title: "pay", rawInput: 0 },
    };
    const line = JSON.stringify({ id: 1, method: "session/request_permission", params });
    peer.line(line.replace('"rawInput":0', `"rawInput":${input.replace(/\n */g, "")}`));
    assert.equal(peer.of("permission")[0].input, input.replace("\\ue000", "\ue000"));
  },

  "a line can arrive in parts of any size"() {
    const peer = asked();
    const update = {
      sessionUpdate: "agent_message_chunk",
      content: { type: "text", text: "週報 100% 😀" },
    };
    const line = JSON.stringify({
      method: "session/update",
      params: { sessionId: SESSION, update },
    });
    for (const byte of Buffer.from(`${line}\n${line}\n`)) peer.client.receive(Uint8Array.of(byte));

    assert.deepEqual(
      peer.of("text").map((event) => event.text),
      ["週報 100% 😀", "週報 100% 😀"],
    );
  },

  "a line without an end closes the connection at the limit"() {
    const peer = asked();
    const part = new Uint8Array(1048575).fill(97);
    peer.client.receive(part);
    assert.equal(peer.disconnects, 0);
    peer.client.receive(part.subarray(0, 1));
    assert.equal(peer.disconnects, 1);
    assert.equal(peer.of("finished")[0].state, "error");
  },

  "a withdrawn request takes no answer"() {
    const peer = asked();
    requestPermission(peer);
    peer.send({ method: "$/cancel_request", params: { requestId: 1 } });
    assert.deepEqual(peer.last().result, CANCELLED);
    assert.equal(peer.of("settled").length, 1);
    const count = peer.sent.length;
    peer.client.answer("allow_once");
    assert.equal(peer.sent.length, count);
  },

  "a cancel answers the open request and each later one"() {
    const peer = asked();
    requestPermission(peer);
    peer.client.cancel();
    assert.equal(peer.sent.at(-2).method, "session/cancel");
    assert.deepEqual(peer.last().result, CANCELLED);
    requestPermission(peer);
    assert.deepEqual(peer.last().result, CANCELLED);
    assert.equal(peer.of("permission").length, 1);
  },

  "a request for another session is refused"() {
    const peer = asked();
    requestPermission(peer, { sessionId: "panel:2" });
    assert.deepEqual(peer.last().result, CANCELLED);
    assert.equal(peer.of("permission").length, 0);
  },

  "the question of the assistant waits until an answer, a drop or a loss"() {
    for (const end of ["ask", "cancel", "lost"]) {
      const peer = asked();
      peer.reply({ stopReason: "end_turn", _meta: { "premura/awaitsInput": true } });
      assert.equal(peer.of("awaitsInput").at(-1).value, true);
      if (end === "ask") {
        peer.client.ask("answer");
        peer.reply({ stopReason: "end_turn" });
      } else peer.client[end]();

      assert.equal(peer.of("awaitsInput").at(-1).value, false);
      if (end === "cancel") assert.equal(peer.last().method, "session/cancel");
    }
  },

  "an error ends the turn and keeps the connection"() {
    const peer = asked();
    peer.send({ id: peer.last().id, error: { code: -32603, message: "Run failed." } });
    assert.equal(peer.of("finished")[0].text, "Run failed.");
    peer.client.ask("next");
    assert.equal(peer.connects, 1);
  },

  "unknown messages change nothing"() {
    const peer = asked();
    const before = peer.events.length;
    peer.send({ method: "_premura/note", params: {} });
    peer.send({ id: "constructor", result: {} });
    peer.update({ sessionUpdate: "usage_update", used: 1 });
    peer.update({ sessionUpdate: "tool_call_update", toolCallId: "r:1", status: "paused" });
    peer.update({ sessionUpdate: "agent_message_chunk", content: { type: "image" } });
    peer.send({
      method: "session/update",
      params: { sessionId: "panel:2", update: { sessionUpdate: "tool_call", toolCallId: "r:1" } },
    });
    assert.equal(peer.events.length, before);
    peer.send({ id: 7, method: "_premura/future", params: {} });
    assert.equal(peer.last().error.code, -32601);
    assert.equal(peer.last().id, 7);
    assert.equal(peer.disconnects, 0);
  },

  "a message that cannot be read closes the connection"() {
    const prompt = { id: 3, result: {} };
    for (const line of ["{", "null", JSON.stringify(prompt), `"${"x".repeat(1048576)}"`]) {
      const peer = asked();
      peer.line(line);
      assert.equal(peer.disconnects, 1);
      assert.equal(peer.of("finished")[0].state, "error");
      // A line that was on its way starts nothing.
      requestPermission(peer);
      assert.equal(peer.last().method, "session/prompt");
    }
  },
};

for (const [name, test] of Object.entries(tests)) {
  try {
    test();
  } catch (error) {
    console.error(`failed: ${name}`);
    throw error;
  }
}
