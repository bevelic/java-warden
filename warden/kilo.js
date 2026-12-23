import { spawn } from "node:child_process";
import { randomUUID } from "node:crypto";
const command = __WARDEN_ARGS__;
const globalScope = __WARDEN_SCOPE__;

// Kilo uses the @kilocode/sdk v1 client passed to server plugins.
export default {
  id: "java-warden",
  async server({ directory, client }) {
    if (!directory || !client?.session?.get || !client.session.promptAsync)
      return {};
    const tasks = new Map();
    async function call(phase, sid, task) {
      return new Promise((resolve) => {
        const args = [
          ...command.slice(1),
          "hook",
          "--client",
          "kilo",
          "--event",
          phase,
        ];
        args.push(...(globalScope ? ["--global"] : ["--project", directory]));
        let child,
          timer,
          done = false,
          data = "";
        const finish = (value) => {
          if (done) return;
          done = true;
          clearTimeout(timer);
          resolve(value);
        };
        try {
          child = spawn(command[0], args, {
            cwd: directory,
            stdio: ["pipe", "pipe", "ignore"],
          });
        } catch {
          finish({});
          return;
        }
        timer = setTimeout(() => {
          child.kill();
          finish({});
        }, 15000);
        child.on("error", () => finish({}));
        child.stdin.on("error", () => {});
        child.stdout.setEncoding("utf8");
        child.stdout.on("data", (chunk) => {
          data += chunk;
          if (data.length > 65536) {
            child.kill();
            finish({});
          }
        });
        child.on("close", (code) => {
          try {
            finish(code === 0 ? JSON.parse(data) : {});
          } catch {
            finish({});
          }
        });
        child.stdin.end(
          JSON.stringify({
            session_id: sid,
            task_id: task.id,
            prompt: task.prompt,
            stop_hook_active: task.count > 0,
            cwd: directory,
            hook_event_name: phase === "start" ? "SessionStart" : "Stop",
          }),
        );
      });
    }
    return {
      "chat.message": async (input, output) => {
        const sid = input.sessionID;
        const previous = tasks.get(sid);
        if (
          previous?.pending &&
          output.parts?.some(
            (p) => p.type === "text" && p.text === previous.pending,
          )
        ) {
          previous.pending = null;
          previous.complete = false;
          return;
        }
        // Unknown sessions and child agents never receive automatic follow-ups.
        let response;
        try {
          response = await client.session.get({
            path: { id: sid },
            signal: AbortSignal.timeout(5000),
          });
        } catch {
          return;
        }
        if (!response.data || response.data.parentID) return;
        const task = {
          id: input.messageID || output.message?.id,
          prompt: output.parts?.find((part) => part.type === "text" && !part.synthetic)?.text?.slice(0, 6000),
          count: 0,
          complete: false,
          busy: false,
        };
        if (!task.id) return;
        tasks.set(sid, task);
        const result = await call("start", sid, task);
        delete task.prompt;
        if (tasks.get(sid) !== task) return;
        const text = result.hookSpecificOutput?.additionalContext;
        if (
          typeof text === "string" &&
          text.trim() &&
          Array.isArray(output.parts)
        ) {
          output.parts.push({
            id: "prt_" + randomUUID().replaceAll("-", ""),
            sessionID: sid,
            messageID: task.id,
            type: "text",
            text: text.slice(0, 2000),
            synthetic: true,
          });
        }
      },
      event: async ({ event }) => {
        const sid =
          event.properties?.sessionID ||
          event.properties?.info?.sessionID ||
          (event.type === "session.deleted"
            ? event.properties?.info?.id
            : undefined);
        const task = tasks.get(sid);
        if (!task) return;
        if (
          event.type === "session.deleted" ||
          event.type === "session.error"
        ) {
          tasks.delete(sid);
          return;
        }
        if (event.type === "message.updated") {
          const info = event.properties.info;
          if (info.role === "assistant") {
            if (info.error) {
              tasks.delete(sid);
              return;
            }
            // Require observed normal completion, rather than idle after an abort.
            task.complete = Boolean(
              info.time?.completed && info.finish === "stop",
            );
          }
          return;
        }
        if (
          event.type !== "session.idle" ||
          !task.complete ||
          task.busy ||
          task.count >= 3
        )
          return;
        task.busy = true;
        task.complete = false;
        try {
          const result = await call("stop", sid, task);
          if (
            tasks.get(sid) !== task ||
            result.decision !== "block" ||
            typeof result.reason !== "string" ||
            !result.reason.trim()
          )
            return;
          task.count += 1;
          task.pending = result.reason.slice(0, 2000);
          // promptAsync schedules the turn without waiting for its idle event.
          await client.session.promptAsync({
            path: { id: sid },
            body: { parts: [{ type: "text", text: task.pending }] },
            signal: AbortSignal.timeout(5000),
          });
        } catch {
          /* Unavailable SDK or cancelled session retains manual verification. */
        } finally {
          task.busy = false;
        }
      },
    };
  },
};
