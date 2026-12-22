import fs from "node:fs/promises";
import assert from "node:assert/strict";
import os from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";
const tmp = await fs.mkdtemp(path.join(os.tmpdir(), "warden-kilo-contract-"));
const source = process.argv[2] || new URL("../warden/kilo.js", import.meta.url);
const fixture = path.join(tmp, "fixture.mjs");
await fs.writeFile(
  fixture,
  `let input='';for await(const c of process.stdin)input+=c;const p=JSON.parse(input);console.log(JSON.stringify(p.hook_event_name==='SessionStart'?{hookSpecificOutput:{additionalContext:'follow Java Warden'}}:{decision:'block',reason:'verify final workspace'}));`,
);
const rendered = (await fs.readFile(source, "utf8"))
  .replace("__WARDEN_ARGS__", JSON.stringify([process.execPath, fixture]))
  .replace("__WARDEN_SCOPE__", "false");
const filename = path.join(tmp, "plugin.mjs");
await fs.writeFile(filename, rendered);
const { default: plugin } = await import(pathToFileURL(filename));
assert.equal(plugin.id, "java-warden");
assert.deepEqual(await plugin.server({}), {});
let sends = [];
const hooks = await plugin.server({
  directory: tmp,
  client: {
    session: {
      get: async ({ path }) => ({
        data: {
          id: path.id,
          ...(path.id === "child" ? { parentID: "root" } : {}),
        },
      }),
      promptAsync: async (p) => {
        sends.push(p);
        await hooks["chat.message"](
          { sessionID: p.path.id, messageID: "synthetic" },
          { message: { id: "synthetic" }, parts: p.body.parts },
        );
        return {};
      },
    },
  },
});
async function start(sid = "root", id = "one") {
  const output = {
    message: { id },
    parts: [{ type: "text", text: "develop" }],
  };
  await hooks["chat.message"]({ sessionID: sid, messageID: id }, output);
  return output;
}
async function event(type, properties) {
  await hooks.event({ event: { type, properties } });
}
async function complete(sid = "root", error) {
  await event("message.updated", {
    info: {
      sessionID: sid,
      role: "assistant",
      time: { completed: 123 },
      finish: "stop",
      error,
    },
  });
}
const idle = () => event("session.idle", { sessionID: "root" });
assert.equal((await start()).parts.at(-1).synthetic, true);
await idle();
assert.equal(sends.length, 0);
await complete();
await Promise.all([idle(), idle()]);
assert.equal(sends.length, 1);
assert.equal(sends[0].path.id, "root");
assert.equal(sends[0].body.parts[0].text, "verify final workspace");
await idle();
assert.equal(sends.length, 1);
await complete();
await idle();
await complete();
await idle();
await complete();
await idle();
assert.equal(sends.length, 3);
await start("root", "two");
await complete();
await idle();
assert.equal(sends.length, 4);
await start("root", "three");
await complete("root", { name: "MessageAbortedError" });
await idle();
assert.equal(sends.length, 4);
await start("root", "four");
await complete();
await event("session.error", { sessionID: "root" });
await idle();
assert.equal(sends.length, 4);
assert.equal((await start("child")).parts.length, 1);
await complete("child");
await event("session.idle", { sessionID: "child" });
assert.equal(sends.length, 4);
await start("root", "five");
await complete();
await event("session.deleted", { sessionID: "root" });
await idle();
assert.equal(sends.length, 4);
console.log(
  "Kilo SDK contract and real subprocess checks passed: setup, context, normal completion, concurrent idle, dedup, cap, new task, abort, error, child and deleted sessions.",
);
