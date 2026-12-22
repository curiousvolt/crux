<script lang="ts">
  import { tick } from "svelte";
  import { router } from "../router.svelte";
  import { api, apiUrl, message } from "../api";
  import { store } from "../store";
  import Logo from "./Logo.svelte";

  type Line = { kind: "you" | "tool" | "detail" | "reply" | "sys" | "err"; text: string };
  const COMMANDS = [
    ["/guide", "switch to guide: pick a project, set goals"], ["/coach", "switch to coach (automatic inside a course)"],
    ["/goal", "set or view your goal  ·  /goal clear"], ["/review", "explain back a stage that took many tries  ·  /review done"], ["/next", "what should I do next?"], ["/hint", "ask for a hint (opens at try 7)"],
    ["/sources", "show what Cruxie can see"], ["/export", "save this chat as a file"], ["/clear", "clear the screen"],
  ] as const;

  let open = $state(false);
  let lines = $state<Line[]>([]);
  let input = $state("");
  let busy = $state(false);
  let forced = $state<"coach" | "guide" | null>(null);
  let cfg = $state<any>(null);
  let info = $state("");
  let sel = $state(0);
  let logEl: HTMLElement | undefined = $state();
  let inputEl: HTMLInputElement | undefined = $state();
  let history: { role: "user" | "assistant"; content: string }[] = [];
  let abort: AbortController | null = null;

  const r = $derived(router.route);
  const inCourse = $derived((r.name === "stage" || r.name === "course") && !!r.slug);
  const autoMode = $derived(inCourse ? "coach" : "guide");
  const mode = $derived(forced ?? autoMode);
  const stageId = $derived(r.name === "stage" ? r.id : undefined);
  $effect(() => { autoMode; forced = null; }); // entering or leaving a course goes back to the automatic mode
  const seesText = $derived(!cfg?.sees ? "" : mode === "guide" ? "sees progress, goal" : "sees " + ["lesson", "tests", "code", "notes"].filter((k) => cfg.sees[k]).join(", "));
  const menu = $derived(input.startsWith("/") && !input.includes(" ") ? COMMANDS.filter((c) => c[0].startsWith(input.toLowerCase())) : []);
  $effect(() => { menu; sel = 0; });

  async function refresh() {
    try { cfg = await api("/cruxie/config"); } catch { cfg = null; }
    try {
      if (mode === "coach" && stageId) {
        const s = await api(`/courses/${r.slug}/stages/${stageId}`);
        info = `${r.slug} › stage ${String(s.n).padStart(2, "0")} · try ${s.attempts} of ${s.solution_after}`;
      } else if (mode === "coach") info = `${r.slug} · pick a stage to talk about it`;
      else {
        const list = ((await api("/courses")).courses as any[]).filter((c) => c.enrolled);
        const g = (await api("/cruxie/goal")).goal;
        info = `library · ${list.reduce((n, c) => n + c.stages_passed, 0)} of ${list.reduce((n, c) => n + c.stages_total, 0)} stages` + (g ? ` · goal: ${g.text}` : "");
      }
    } catch { info = ""; }
  }
  function toggle() { open = !open; if (open) { refresh(); tick().then(() => inputEl?.focus()); } else abort?.abort(); }
  function key(e: KeyboardEvent) { if ((e.metaKey || e.ctrlKey) && e.key === "/") { e.preventDefault(); toggle(); } }
  $effect(() => { if (open) { r; mode; refresh(); } });
  const scroll = () => tick().then(() => { if (logEl) logEl.scrollTop = logEl.scrollHeight; });
  const push = (kind: Line["kind"], text: string) => { lines.push({ kind, text }); scroll(); };

  async function send(text: string, target?: { course: string; stage: string }) {
    if (!cfg?.configured) { push("sys", "Cruxie is not connected yet. Open Settings → Cruxie & API to add a model."); return; }
    push("you", text); history.push({ role: "user", content: text });
    busy = true; abort = new AbortController();
    const reply: Line = { kind: "reply", text: "" };
    try {
      const notes = cfg.sees?.notes && stageId ? store.get(`notes:${r.slug}:${stageId}`) : "";
      const res = await fetch(apiUrl("/cruxie/chat"), { method: "POST", headers: { "Content-Type": "application/json" }, signal: abort.signal,
        body: JSON.stringify({ mode: target ? "coach" : mode, course: target ? target.course : mode === "coach" ? r.slug : undefined, stage: target ? target.stage : mode === "coach" ? stageId : undefined, notes, messages: history.slice(-20) }) });
      if (!res.ok || !res.body) { let m = `The server answered with code ${res.status}.`; try { m = (await res.json()).error || m; } catch { /* keep */ } throw new Error(m); }
      const reader = res.body.getReader(); const dec = new TextDecoder(); let buf = ""; let started = false; let answer = "";
      for (;;) {
        const { done, value } = await reader.read(); if (done) break;
        buf += dec.decode(value, { stream: true });
        let i: number;
        while ((i = buf.indexOf("\n\n")) >= 0) {
          const chunk = buf.slice(0, i); buf = buf.slice(i + 2);
          if (!chunk.startsWith("data: ")) continue;
          const ev = JSON.parse(chunk.slice(6));
          if (ev.type === "context") for (const it of ev.items) push("tool", it.text);
          else if (ev.type === "delta") { if (!started) { lines.push(reply); started = true; } answer += ev.text; lines[lines.length - 1].text = answer; scroll(); }
          else if (ev.type === "error") push("err", ev.message);
        }
      }
      if (answer) history.push({ role: "assistant", content: answer });
    } catch (e) { if ((e as Error).name !== "AbortError") push("err", (e as Error).message); }
    busy = false;
  }

  async function command(raw: string) {
    const [cmd, ...rest] = raw.trim().split(/\s+/); const arg = rest.join(" ");
    switch (cmd.toLowerCase()) {
      case "/guide": forced = "guide"; push("sys", "switched to guide · reads your progress and goal"); break;
      case "/coach": forced = "coach"; push("sys", inCourse ? "switched to coach · reads the lesson and your tests" : "coach needs a course open. Open a stage first."); if (!inCourse) forced = null; break;
      case "/review": {
        try {
          const q = await api("/review");
          if (arg === "done") {
            const first = q.due[0]; if (!first) { push("sys", "nothing to mark: no review is due"); break; }
            const after = await api("/review", { course: first.course, stage: first.stage });
            push("sys", `marked done: ${first.title}. ${after.due.length} left`); break;
          }
          if (!q.due.length) { push("sys", q.upcoming.length ? `nothing due yet. Next: ${q.upcoming[0].title}, on ${q.upcoming[0].due_at.slice(0, 10)}` : "nothing to review. Stages that take 7 or more tries come back after a week."); break; }
          const d = q.due[0];
          push("sys", `reviewing stage ${String(d.n).padStart(2, "0")} · ${d.title} (${d.attempts} tries). ${q.due.length - 1} more waiting. Answer in your own words, then /review done`);
          await send(`Quiz me on stage ${d.n} "${d.title}". Ask me to explain back, in my own words, the one idea that made me need ${d.attempts} tries. Ask only one question, and do not tell me the answer yet.`, { course: d.course, stage: d.stage });
        } catch (e) { push("err", message(e)); }
        break;
      }
      case "/clear": lines = []; history = []; break;
      case "/next": await send("What should I do next, given where I am?"); break;
      case "/hint": await send("Can I have a hint for this stage?"); break;
      case "/goal":
        try {
          if (!arg) { const g = (await api("/cruxie/goal")).goal; push("sys", g ? `goal: ${g.text}` : "no goal yet. Try: /goal finish llm-engine by Jan 31"); }
          else if (arg === "clear") { await api("/cruxie/goal", { text: "" }); push("sys", "goal cleared"); }
          else { await api("/cruxie/goal", { text: arg }); push("sys", `goal saved: ${arg}`); }
          refresh();
        } catch (e) { push("err", message(e)); }
        break;
      case "/sources": {
        if (!cfg) { push("err", "Could not read the setup."); break; }
        const s = cfg.sees; push("sys", `model: ${cfg.configured ? cfg.provider + " · " + cfg.model : "not connected"}`);
        push("detail", `lesson ${s.lesson ? "on" : "off"} · tests ${s.tests ? "on" : "off"} · your code ${s.code ? "on" : "off"} · notes ${s.notes ? "on" : "off"}`); break;
      }
      case "/export": {
        const md = lines.map((l) => (l.kind === "you" ? "**you:** " : l.kind === "reply" ? "**cruxie:** " : "_") + l.text + (l.kind === "tool" || l.kind === "sys" || l.kind === "detail" ? "_" : "")).join("\n\n");
        const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([md], { type: "text/markdown" })); a.download = "cruxie-chat.md"; a.click(); URL.revokeObjectURL(a.href); break;
      }
      default: push("err", `unknown command ${cmd}. Type / to see the list.`);
    }
  }
  async function submit() {
    const text = input.trim(); if (!text || busy) return; input = "";
    if (text.startsWith("/")) await command(text); else await send(text);
  }
  function onkey(e: KeyboardEvent) {
    if (menu.length && (e.key === "ArrowDown" || e.key === "ArrowUp")) { e.preventDefault(); sel = (sel + (e.key === "ArrowDown" ? 1 : menu.length - 1)) % menu.length; }
    else if (menu.length && (e.key === "Tab" || (e.key === "Enter" && input !== menu[sel][0]))) { e.preventDefault(); input = menu[sel][0] + " "; if (e.key === "Enter" && ["/clear", "/next", "/hint", "/sources", "/export", "/guide", "/coach", "/review"].includes(menu[sel][0])) { input = menu[sel][0]; submit(); } }
    else if (e.key === "Enter") { e.preventDefault(); submit(); }
    else if (e.key === "Escape") { if (input) input = ""; else toggle(); }
  }
  const prefix: Record<Line["kind"], string> = { you: ">", tool: "●", detail: "⎿", reply: "●", sys: "·", err: "!" };
</script>

<svelte:window onkeydown={key} />

{#if !open}
  <button type="button" class="cx-pill" onclick={toggle} aria-label="Ask Cruxie (Ctrl+/)"><Logo size={18} /><span>cruxie</span><i class="cur"></i><kbd>⌘/</kbd></button>
{:else}
  <section class="term cx" aria-label="Cruxie">
    <div class="term-bar"><div class="who"><Logo size={16} /> cruxie <span class="term-badge">{mode}</span></div><div class="meta"><span>⌘/ to close</span><button type="button" class="replay" onclick={toggle} aria-label="Close Cruxie">×</button></div></div>
    <div class="cx-log" bind:this={logEl} aria-live="polite">
      <div class="term-banner"><Logo size={46} /><div><b>Cruxie</b><span>{info || "…"}</span><span>{mode} · {forced ? "chosen with /" + mode : "started automatically"} · /{mode === "coach" ? "guide" : "coach"} to switch</span></div></div>
      {#if cfg && !cfg.configured}<p class="cx-setup">Not connected. <a href="#/settings/cruxie" onclick={toggle}>Add a model in Settings</a> to talk to Cruxie. Slash commands that read local data still work.</p>{/if}
      {#each lines as l}<div class={"ln " + (l.kind === "you" ? "you" : l.kind === "tool" ? "tool" : l.kind === "detail" ? "detail" : l.kind === "reply" ? "reply" : l.kind === "err" ? "err" : "detail")}><i>{prefix[l.kind]}</i><span class="cx-t">{l.text}</span></div>{/each}
      {#if busy && !lines.length}<div class="ln tool"><i>●</i><span>thinking…</span></div>{/if}
    </div>
    {#if menu.length}
      <div class="cx-menu" role="listbox">{#each menu as c, i}<button type="button" role="option" aria-selected={i === sel} class:sel={i === sel} onmousedown={(e) => { e.preventDefault(); input = c[0] + " "; inputEl?.focus(); }}><code>{c[0]}</code><span>{c[1]}</span></button>{/each}</div>
    {/if}
    <div class="cx-in"><span class="pr">›</span><input bind:this={inputEl} bind:value={input} onkeydown={onkey} placeholder={mode === "coach" ? "ask about this stage, or type / for commands" : "tell Cruxie where you are and what you want"} aria-label="Message Cruxie" disabled={busy} /></div>
    <div class="term-status"><span><span class="dot"></span>{mode}{forced ? "" : " · auto"} {cfg?.configured ? "· " + cfg.model : "· not connected"}</span><span>{seesText}</span></div>
  </section>
{/if}
