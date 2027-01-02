// The client side of the protocol with the assistant: a subset of ACP v1, which
// is JSON-RPC in lines. Pure, so QML and the node tests share it. The engine of
// QML parses no object spread, and node does.

// Bytes of one line with its end, in both directions.
var LINE_LIMIT = 1048576;
// Milliseconds: from the connect to a session, and from a cancel to its answer.
var START_LIMIT = 10000;
var CANCEL_LIMIT = 10000;

var UNREADABLE = "The assistant sent a message that the panel cannot read.";

var STATUSES = ["pending", "in_progress", "completed", "failed"];

// A JSON string, or a number.
var SCALAR = /"[^"\\]*(?:\\.[^"\\]*)*"|-?\d[\d.eE+-]*/g;

// The text of a line in UTF-8. Wrong bytes throw an error.
function decode(parts) {
  let text = "";
  for (const part of parts)
    for (const byte of part)
      text += byte < 0x80 && byte !== 0x25 ? String.fromCharCode(byte) : `%${byte.toString(16)}`;

  return decodeURIComponent(text);
}

// The arguments of a request as indented JSON, with each number as the line has
// it. A number of this engine has 53 bits, so a large one would show another
// value than the tool gets.
function inputText(text) {
  let code = 0xe000;
  const lower = text.toLowerCase();
  while (lower.includes(String.fromCharCode(code)) || lower.includes(`\\u${code.toString(16)}`))
    code++;

  // Each number becomes a string with a mark that the line does not have.
  const mark = String.fromCharCode(code);
  const marked = text.replace(SCALAR, (part) => (part[0] === '"' ? part : `"${mark}${part}"`));
  const input = JSON.parse(marked).params.toolCall.rawInput;

  return JSON.stringify(input, null, 2).replace(new RegExp(`"${mark}([^"]*)"`, "g"), "$1");
}

// The size of a text in UTF-8.
function bytes(text) {
  let size = 0;
  for (let index = 0; index < text.length; index++) {
    const code = text.charCodeAt(index);
    // The two halves of a surrogate pair make four bytes together.
    if (code < 0x80) size += 1;
    else if (code < 0x800 || (code >= 0xd800 && code <= 0xdfff)) size += 2;
    else size += 3;
  }

  return size;
}

function check(valid) {
  if (!valid) throw new Error("invalid message");
}

// `host` has these functions:
// - connect() and disconnect(). The owner reports with connected() and lost().
// - write(line).
// - wait(milliseconds): call expired() after that time. 0 stops the wait.
// - event(name, data): what changed for the person.
function client(host) {
  // closed, starting or ready
  let phase = "closed";
  let session = "";
  let nextId = 1;
  let calls = new Map();
  // { text, sent, cancelled, permission }
  let turn = null;
  let awaitsInput = false;
  // The bytes of a line whose end did not arrive yet.
  let parts = [];
  let size = 0;

  function line(message) {
    return `${JSON.stringify(Object.assign({ jsonrpc: "2.0" }, message))}\n`;
  }

  function send(message) {
    host.write(line(message));
  }

  function request(method, params, done) {
    const id = nextId++;
    const text = line({ id, method, params });
    if (bytes(text) > LINE_LIMIT) return false;

    calls.set(id, done);
    host.write(text);

    return true;
  }

  function setAwaitsInput(value) {
    if (awaitsInput === value) return;

    awaitsInput = value;
    host.event("awaitsInput", { value });
  }

  // `state` is a stop reason of ACP, or `error` with a text.
  function finish(state, text) {
    const last = turn;
    turn = null;
    host.wait(0);
    if (last.permission) host.event("settled", {});

    host.event("finished", { state, text: text ?? "", question: last.text, sent: last.sent });
  }

  function forget() {
    phase = "closed";
    session = "";
    calls = new Map();
    parts = [];
    size = 0;
    host.wait(0);
  }

  function fail(text) {
    forget();
    host.disconnect();
    setAwaitsInput(false);
    if (turn) finish("error", text);
    else host.event("error", { text });
  }

  function prompt() {
    const params = { sessionId: session, prompt: [{ type: "text", text: turn.text }] };
    turn.sent = request("session/prompt", params, (error, result) => {
      if (error) {
        finish("error", String(error.message));
        return;
      }

      check(typeof result.stopReason === "string");
      // A cancel that crossed the question drops it on the other side too.
      setAwaitsInput(result._meta?.["premura/awaitsInput"] === true && !turn.cancelled);
      finish(result.stopReason);
    });
    if (!turn.sent) finish("error", "The question is too long.");
  }

  function begin() {
    const params = {
      protocolVersion: 1,
      clientCapabilities: {},
      clientInfo: { name: "forma-assistant", version: "1" },
    };
    request("initialize", params, (error, result) => {
      if (error) fail(String(error.message));
      else if (result.protocolVersion !== 1) fail("The assistant speaks another version of ACP.");
      else request("session/new", { cwd: "/", mcpServers: [] }, open);
    });
  }

  function open(error, result) {
    if (error) {
      fail(String(error.message));
      return;
    }

    check(typeof result.sessionId === "string");
    session = result.sessionId;
    phase = "ready";
    host.wait(0);
    host.event("session", {});
    prompt();
  }

  function update(params) {
    const change = params.update;
    check(typeof params.sessionId === "string" && typeof change.sessionUpdate === "string");
    if (!turn || params.sessionId !== session) return;

    if (change.sessionUpdate === "agent_message_chunk") {
      if (change.content.type !== "text") return;

      check(typeof change.content.text === "string");
      host.event("text", { id: String(change.messageId ?? ""), text: change.content.text });
    } else if (
      change.sessionUpdate === "tool_call" ||
      change.sessionUpdate === "tool_call_update"
    ) {
      check(typeof change.toolCallId === "string");
      if (change.status !== undefined && !STATUSES.includes(change.status)) return;

      host.event("tool", {
        id: change.toolCallId,
        title: String(change.title ?? ""),
        status: String(change.status ?? ""),
      });
    }
  }

  function ask(id, params, text) {
    const call = params.toolCall;
    const kinds = params.options.map((option) => option.kind);
    check(typeof call.title === "string" && call.rawInput !== undefined);
    check(kinds.includes("allow_once") && kinds.includes("reject_once"));
    const wanted = turn && params.sessionId === session && !turn.cancelled && !turn.permission;
    if (!wanted) {
      send({ id, result: { outcome: { outcome: "cancelled" } } });
      return;
    }

    turn.permission = { id, options: params.options };
    host.event("permission", {
      title: call.title,
      input: inputText(text),
      seconds: Number(params._meta?.["premura/timeoutSeconds"]) || 0,
    });
  }

  function settle(outcome) {
    const { id } = turn.permission;
    turn.permission = null;
    send({ id, result: { outcome } });
    host.event("settled", {});
  }

  function dispatch(text) {
    const message = JSON.parse(text);
    const { id, method, params } = message;
    if (method === undefined) {
      const done = calls.get(id);
      calls.delete(id);
      if (done) done(message.error, message.result);
      // The other side reports a fault of this one.
      else if (message.error) host.event("log", { text: String(message.error.message) });
    } else if (id !== undefined) {
      if (method === "session/request_permission") ask(id, params, text);
      else send({ id, error: { code: -32601, message: "Method not found" } });
    } else if (method === "session/update") {
      update(params);
    } else if (method === "$/cancel_request") {
      if (turn?.permission?.id === params.requestId) settle({ outcome: "cancelled" });
    }
  }

  return {
    // Starts a turn. Returns whether it did: only one is open at a time. The
    // events of a failed connect can come before the return.
    ask(text) {
      if (turn) return false;

      turn = { text, sent: false, cancelled: false, permission: null };
      if (phase === "ready") {
        prompt();
      } else {
        phase = "starting";
        host.wait(START_LIMIT);
        host.connect();
      }

      return true;
    },
    // Ends the turn, or drops the question of the assistant that waits.
    cancel() {
      if (turn?.cancelled || (!turn && !awaitsInput)) return;

      if (turn && !turn.sent) {
        forget();
        host.disconnect();
        finish("cancelled");

        return;
      }

      send({ method: "session/cancel", params: { sessionId: session } });
      setAwaitsInput(false);
      if (!turn) return;

      turn.cancelled = true;
      host.wait(CANCEL_LIMIT);
      if (turn.permission) settle({ outcome: "cancelled" });
    },
    // `kind` is "allow_once" or "reject_once".
    answer(kind) {
      if (!turn?.permission) return;

      const { optionId } = turn.permission.options.find((option) => option.kind === kind);
      settle({ outcome: "selected", optionId });
    },
    connected() {
      if (phase === "starting") begin();
    },
    // Takes the next bytes of the connection, in parts of any size.
    receive(chunk) {
      let start = 0;
      // Bytes can still arrive after the panel closed the connection.
      while (phase !== "closed" && start < chunk.length) {
        const found = chunk.indexOf(10, start);
        const end = found < 0 ? chunk.length : found;
        parts.push(chunk.subarray(start, end));
        size += end - start;
        start = end + 1;
        try {
          check(size < LINE_LIMIT);
          if (found < 0) return;

          const text = decode(parts);
          parts = [];
          size = 0;
          dispatch(text);
        } catch (error) {
          host.event("log", { text: String(error) });
          fail(UNREADABLE);
        }
      }
    },
    // Quickshell can report one loss as an error and as a change of the state.
    lost() {
      if (phase === "closed") return;

      const started = phase === "ready";
      forget();
      setAwaitsInput(false);
      if (!turn) return;

      finish(
        "error",
        started
          ? "The connection to the assistant was lost. Completed actions stay."
          : "The assistant does not answer, or it refuses this account.",
      );
    },
    expired() {
      if (phase === "starting") fail("The assistant does not answer.");
      else if (turn?.cancelled)
        fail("The assistant did not confirm the cancel. Completed actions stay.");
    },
  };
}
