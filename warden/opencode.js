import { spawn } from 'node:child_process';
const command = __WARDEN_ARGS__;
const globalScope = __WARDEN_SCOPE__;

export default {
  id: 'java-warden',
  async setup(ctx) {
    if (!ctx.location?.directory || !ctx.session?.hook || !ctx.session?.synthetic) return;
    const cwd = ctx.location.directory;
    const begun = new Map();
    const incoming = new Map();
    const busy = new Set();
    const continuations = new Map();
    const epochs = new Map();
    async function call(event, sid) {
      return new Promise((resolve) => {
        const args = [...command.slice(1), 'hook', '--client', 'opencode', '--event', event];
        if (globalScope) args.push('--global');
        else args.push('--project', cwd);
        let child;
        try { child = spawn(command[0], args, { cwd, stdio: ['pipe', 'pipe', 'ignore'] }); }
        catch { resolve({}); return; }
        let output = '';
        let finished = false;
        const done = (value) => { if (finished) return; finished = true; clearTimeout(timer); resolve(value); };
        const timer = setTimeout(() => { child.kill(); done({}); }, 15000);
        child.on('error', () => done({}));
        child.stdout.setEncoding('utf8');
        child.stdout.on('data', (data) => {
          output += data.toString('utf8');
          if (output.length > 65536) { child.kill(); done({}); }
        });
        child.on('close', (code) => {
          if (code !== 0) { done({}); return; }
          try { done(JSON.parse(output)); } catch { done({}); }
        });
        child.stdin.on('error', () => {});
        child.stdin.end(JSON.stringify({ session_id: sid, ...incoming.get(sid), cwd, stop_hook_active: (continuations.get(sid) || 0) > 0, hook_event_name: event === 'start' ? 'SessionStart' : 'Stop' }));
      });
    }
    await ctx.session.hook('prompt', (event) => {
      incoming.set(event.sessionID, {task_id: event.messageID, prompt: event.prompt?.text?.slice(0, 6000)});
      epochs.set(event.sessionID, (epochs.get(event.sessionID) || 0) + 1);
      continuations.delete(event.sessionID);
      begun.delete(event.sessionID);
    });
    // Context runs for genuine primary work, but not title/generate requests.
    await ctx.session.hook('context', async (event) => {
      if (!begun.has(event.sessionID)) begun.set(event.sessionID, call('start', event.sessionID));
      const result = await begun.get(event.sessionID);
      const current = incoming.get(event.sessionID);
      if (current) delete current.prompt;
      const text = result.hookSpecificOutput?.additionalContext;
      if (text && Array.isArray(event.system) && !event.system.some(part => part.text === text)) {
        event.system.push({ type: 'text', text });
      }
    });
    // OpenCode 2.6 exposes this registration point as experimental.
    try { await ctx.session.hook('experimental.idle', async (event) => {
      const sid = event.sessionID;
      if (!begun.has(sid) || busy.has(sid) || event.background?.length || (continuations.get(sid) || 0) >= 3) return;
      const epoch = epochs.get(sid) || 0;
      busy.add(sid);
      try {
        const result = await call('stop', sid);
        if ((epochs.get(sid) || 0) !== epoch) return;
        if (result.decision !== 'block' || typeof result.reason !== 'string' || !result.reason.trim()) return;
        continuations.set(sid, (continuations.get(sid) || 0) + 1);
        await ctx.session.synthetic({ sessionID: sid, text: result.reason.slice(0, 2000) });
      } finally { busy.delete(sid); }
    }); } catch { /* Unsupported versions retain the Skill. */ }
  },
};
