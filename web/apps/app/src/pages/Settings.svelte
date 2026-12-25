<script lang="ts">
  import { api, message } from "../api";
  import { store, getTheme, setTheme, type Theme } from "../store";
  let fileInput: HTMLInputElement | undefined = $state();
  let { tab }: { tab?: string } = $props();
  const tabs = [["appearance", "Appearance"], ["data", "Your data"], ["cruxie", "Cruxie"]] as const;
  const cur = $derived(tabs.some((t) => t[0] === tab) ? tab! : "appearance");

  let theme = $state<Theme>(getTheme());
  let dots = $state(store.get("dots") !== "off");
  $effect(() => { setTheme(theme); });
  $effect(() => { store.set("dots", dots ? "" : "off"); document.documentElement.classList.toggle("no-dots", !dots); });

  let cx = $state<any>(null);
  let cxProvider = $state(""); let cxModel = $state(""); let cxBase = $state(""); let cxKey = $state("");
  let cxSees = $state({ lesson: true, tests: true, code: false, notes: false });
  let cxMsg = $state(""); let cxBad = $state(false);
  async function loadCx() {
    try { cx = await api("/cruxie/config"); cxProvider = cx.provider || "gemini"; cxModel = cx.model || cx.providers.find((p: any) => p.id === cxProvider)?.example_model || ""; cxBase = cx.base_url; cxSees = { ...cx.sees }; } catch (e) { cxBad = true; cxMsg = message(e); }
  }
  loadCx();
  const prov = $derived(cx?.providers.find((p: any) => p.id === cxProvider));
  // the connection check: one tiny request with the form's values; never needed to save
  let cxTest = $state<{ state: "idle" | "testing" | "ok" | "bad"; text: string }>({ state: "idle", text: "" });
  let cxTestRun = 0;
  const cxLabels: Record<string, string> = { key: "Key not accepted", model: "Model not found", access: "No access", quota: "Over the limit", unreachable: "Cannot reach the provider", timeout: "Timed out", other: "Not working" };
  function resetTest() { cxTestRun++; cxTest = { state: "idle", text: "" }; }
  async function testCx() {
    const run = ++cxTestRun;
    cxTest = { state: "testing", text: "Testing…" };
    try {
      const r = await api("/cruxie/test", { provider: cxProvider, model: cxModel, base_url: cxBase, api_key: cxKey });
      if (run !== cxTestRun) return;
      cxTest = r.ok ? { state: "ok", text: r.message } : { state: "bad", text: `${cxLabels[r.kind] ?? cxLabels.other}. ${r.message}` };
    } catch (e) {
      if (run !== cxTestRun) return;
      cxTest = { state: "bad", text: `Cannot reach the Crux server. ${message(e)}` };
    }
  }
  async function saveCx() {
    cxMsg = ""; cxBad = false;
    try {
      cx = await api("/cruxie/config", { provider: cxProvider, model: cxModel, base_url: cxBase, api_key: cxKey, sees: cxSees });
      cxKey = ""; cxMsg = cx.configured ? "Saved. Cruxie is connected." : "Saved, but something is still missing: a model name, a key or a base URL.";
      if (cx.configured) testCx();
    } catch (e) { cxBad = true; cxMsg = message(e); }
  }
  async function clearCx() {
    try { cx = await api("/cruxie/config", { clear: true }); cxKey = ""; cxModel = ""; cxBase = ""; cxMsg = "Disconnected. The saved key was deleted."; cxBad = false; } catch (e) { cxBad = true; cxMsg = message(e); }
  }

  let status = $state(""); let bad = $state(false);
  let confirmText = $state("");
  async function exportAll() {
    status = ""; bad = false;
    try {
      const data = await api("/export");
      const blob = new Blob([JSON.stringify({ ...data, notes: store.all() }, null, 2)], { type: "application/json" });
      const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = `crux-export-${new Date().toISOString().slice(0, 10)}.json`; a.click(); URL.revokeObjectURL(a.href);
      status = "Saved. The file holds your progress and the notes in this browser.";
    } catch (e) { bad = true; status = message(e); }
  }
  async function importFile(e: Event) {
    status = ""; bad = false;
    const file = (e.target as HTMLInputElement).files?.[0];
    if (!file) return;
    try {
      const data = JSON.parse(await file.text());
      if (data?.crux_export !== 1) throw new Error("That is not a Crux export file.");
      await api("/import", { progress: data.progress });
      for (const [k, v] of Object.entries(data.notes ?? {})) if (k.startsWith("crux:") && !k.startsWith("crux:theme") && typeof v === "string") localStorage.setItem(k, v);
      status = "Imported. Your progress and notes are back.";
    } catch (err) { bad = true; status = message(err); }
    (e.target as HTMLInputElement).value = "";
  }
  async function reset() {
    status = ""; bad = false;
    try { await api("/reset", { confirm: "reset" }); store.clear(); confirmText = ""; status = "Progress and notes cleared. Your code folders are untouched."; } catch (e) { bad = true; status = message(e); }
  }
</script>

<header class="prog-head">
  <div><h1 class="course-title">Settings</h1></div>
</header>

<div class="settings">
  <nav class="settings-nav" aria-label="Settings sections">
    {#each tabs as [k, label]}<a href={"#/settings/" + k} aria-current={cur === k ? "page" : undefined}>{label}</a>{/each}
  </nav>

  <div>
  {#if cur === "appearance"}
    <section class="group"><h2>Appearance</h2>
      <h3>Theme</h3>
      <div class="seg" role="radiogroup" aria-label="Theme">{#each ["light", "dark", "system"] as t}<label class:on={theme === t}><input type="radio" name="theme" value={t} bind:group={theme} />{t[0].toUpperCase() + t.slice(1)}</label>{/each}</div>
      <p>Light is the default. Dark is for when you want it; System follows your computer.</p>
    </section>
    <section class="group"><h2>Pictures</h2>
      <div class="toggles"><label class="switch"><span>Show the dot pictures on course pages</span><input class="toggle" type="checkbox" bind:checked={dots} /></label></div>
    </section>
  {:else if cur === "data"}
    <section class="group"><h2>Keep a copy</h2>
      <p>One file with your progress, notes and answers. Import it on another computer to carry on there.</p>
      <div class="actions"><button class="btn" onclick={exportAll}>Export</button><button class="btn" onclick={() => fileInput?.click()}>Import</button><input bind:this={fileInput} hidden type="file" accept="application/json,.json" onchange={importFile} /></div>
      {#if status}<p class={"status-line" + (bad ? " bad" : " ok")} role="status">{status}</p>{/if}
    </section>
    <section class="group"><h2>Start over</h2>
      <p>Clears your progress and notes. Your code folders stay as they are. Type <code>reset</code> to enable the button.</p>
      <div class="actions"><input class="confirm" bind:value={confirmText} placeholder="reset" aria-label="Type reset to confirm" /><button class="btn is-danger" disabled={confirmText !== "reset"} onclick={reset}>Reset progress</button></div>
    </section>
  {:else}
    <section class="group"><h2>Connect a model</h2>
      <p>Your key is saved in a file on this computer. It goes only to the provider you pick.</p>
      {#if cx}
        <div class="form-grid">
          <label class="field">Provider<select bind:value={cxProvider} onchange={resetTest}>{#each cx.providers as p}<option value={p.id}>{p.label}</option>{/each}</select>{#if cxProvider === "gemini"}<span class="hint">A free key works.</span>{/if}</label>
          <label class="field">Model<input bind:value={cxModel} oninput={resetTest} placeholder={prov?.example_model || "model name, as the provider calls it"} /><span class="hint">As your provider spells it.</span></label>
          <div class="test-row wide">
            <button type="button" class="btn-outline" onclick={testCx} disabled={cxTest.state === "testing"} aria-busy={cxTest.state === "testing"}>Test connection</button>
            {#if cxTest.state !== "idle"}<p class={"test-result is-" + cxTest.state} role="status">{#if cxTest.state === "ok"}<svg viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 8.5 6.5 12 13 4.5"/></svg>{:else if cxTest.state === "bad"}<svg viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" aria-hidden="true"><path d="M4 4l8 8M12 4l-8 8"/></svg>{/if}<span>{cxTest.text}</span></p>{/if}
          </div>
          {#if prov?.needs_base_url}<label class="field wide">Base URL<input bind:value={cxBase} oninput={resetTest} placeholder="http://localhost:11434/v1" /></label>{/if}
          <label class="field wide">API key{prov && !prov.needs_key ? " (optional)" : ""}<input type="password" bind:value={cxKey} oninput={resetTest} autocomplete="off" placeholder={cx.key_saved ? "saved · leave blank to keep" : "paste your key"} /><span class="hint">{cx.key_saved ? "Saved. Paste a new one to replace it." : "Paste it once. It is not shown again."}</span></label>
        </div>
        {#if cxProvider === "gemini"}
          <p class="small">Get a free key at <a class="link" href="https://aistudio.google.com/apikey" target="_blank" rel="noopener noreferrer">Google AI Studio</a>. On the free tier, Google uses what you send to improve its products, so leave “Your code” off if that matters to you.</p>
        {/if}
        <h3>What Cruxie can see</h3>
        <div class="toggles">
          <label class="switch"><span>The lesson you are on</span><input class="toggle" type="checkbox" bind:checked={cxSees.lesson} /></label>
          <label class="switch"><span>Your latest test result</span><input class="toggle" type="checkbox" bind:checked={cxSees.tests} /></label>
          <label class="switch"><span>Your code</span><input class="toggle" type="checkbox" bind:checked={cxSees.code} /></label>
          <label class="switch"><span>Your notes for the stage</span><input class="toggle" type="checkbox" bind:checked={cxSees.notes} /></label>
        </div>
        <p class="small">Code and notes go to your provider when these are on. Hints and solutions are added to what Cruxie reads only after they unlock: the hint at 7 tries, the solution at 10. Your progress and goal are always included.</p>
        <div class="actions"><button class="btn btn-primary" onclick={saveCx}>Save</button>{#if cx.key_saved || cx.configured}<button class="btn btn-quiet" onclick={clearCx}>Disconnect</button>{/if}</div>
        {#if cxMsg}<p class={"status-line" + (cxBad ? " bad" : " ok")} role="status">{cxMsg}</p>{/if}
      {:else if cxMsg}<p class="status-line bad" role="alert">{cxMsg}</p>{:else}<p class="dim">Loading…</p>{/if}
    </section>
  {/if}
  </div>
</div>
