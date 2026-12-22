<script lang="ts">
  import { api, message } from "../api";
  import { store, getTheme, setTheme, type Theme } from "../store";
  let { tab }: { tab?: string } = $props();
  const tabs = [["cruxie", "Cruxie & API"], ["data", "Data"], ["appearance", "Appearance"]] as const;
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
  async function saveCx() {
    cxMsg = ""; cxBad = false;
    try {
      cx = await api("/cruxie/config", { provider: cxProvider, model: cxModel, base_url: cxBase, api_key: cxKey, sees: cxSees });
      cxKey = ""; cxMsg = cx.configured ? "Saved. Cruxie is connected." : "Saved, but something is still missing: a model name, a key or a base URL.";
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

<div class="page">
  <header class="phead tx-dots"><div><p class="eyebrow">Settings</p><h1>Make it yours.</h1></div></header>
  <div class="tabs wide" role="tablist">
    {#each tabs as [k, label]}<a role="tab" href={"#/settings/" + k} class:on={cur === k} aria-selected={cur === k}>{label}</a>{/each}
  </div>

  {#if cur === "appearance"}
    <section class="group"><h3>Theme</h3>
      <div class="seg" role="radiogroup" aria-label="Theme">{#each ["system", "dark", "light"] as t}<label class:on={theme === t}><input type="radio" name="theme" value={t} bind:group={theme} />{t[0].toUpperCase() + t.slice(1)}</label>{/each}</div>
    </section>
    <section class="group"><h3>Dot texture</h3><label class="switch"><input type="checkbox" bind:checked={dots} /><span>Show the dot texture behind headings</span></label></section>
  {:else if cur === "data"}
    <section class="group"><h3>Your data</h3>
      <p>Progress is a plain file at <code>data/progress.json</code>. Notes and answers live in this browser. Export saves both together.</p>
      <div class="actions"><button class="btn btn-secondary" onclick={exportAll}>Export</button><label class="btn btn-secondary file">Import<input type="file" accept="application/json,.json" onchange={importFile} /></label></div>
      {#if status}<p class={bad ? "bad" : "ok"} role="status">{status}</p>{/if}
    </section>
    <section class="group danger"><h3>Reset</h3>
      <p>Clears your progress and notes. Your code folders are never touched. Type <code>reset</code> to enable the button.</p>
      <div class="actions"><input class="confirm" bind:value={confirmText} placeholder="reset" aria-label="Type reset to confirm" /><button class="btn btn-danger" disabled={confirmText !== "reset"} onclick={reset}>Reset progress</button></div>
    </section>
  {:else}
    <section class="group"><h3>Connect a model</h3>
      <p>Cruxie uses your own model and key. The key is saved in <code>data/tutor.json</code> on this computer and goes only to the provider you choose, from the Crux server, never from the page.</p>
      {#if cx}
        <div class="form">
          <label>Provider<select bind:value={cxProvider}>{#each cx.providers as p}<option value={p.id}>{p.label}</option>{/each}</select></label>
          <label>Model<input bind:value={cxModel} placeholder={prov?.example_model || "model name, as the provider calls it"} /></label>
          {#if prov?.needs_base_url}<label>Base URL<input bind:value={cxBase} placeholder="http://localhost:11434/v1" /></label>{/if}
          <label>API key{prov && !prov.needs_key ? " (optional)" : ""}<input type="password" bind:value={cxKey} autocomplete="off" placeholder={cx.key_saved ? "saved · leave blank to keep" : "paste your key"} /></label>
        </div>
        {#if cxProvider === "gemini"}
          <p class="small">Get a free key at <a href="https://aistudio.google.com/apikey" target="_blank" rel="noopener noreferrer">Google AI Studio</a> and paste it above. On the free tier, Google uses what you send to improve its products, so leave “Your code” off if that matters to you.</p>
        {/if}
        <h3 class="sub3">What Cruxie can see</h3>
        <div class="sees">
          <label class="switch"><input type="checkbox" bind:checked={cxSees.lesson} /><span>The lesson of the stage you are on</span></label>
          <label class="switch"><input type="checkbox" bind:checked={cxSees.tests} /><span>Your latest test result</span></label>
          <label class="switch"><input type="checkbox" bind:checked={cxSees.code} /><span>Your code (sent to your provider)</span></label>
          <label class="switch"><input type="checkbox" bind:checked={cxSees.notes} /><span>Your notes for the stage (sent to your provider)</span></label>
        </div>
        <p class="dim small">Hints and solutions are added to what Cruxie reads only after they unlock: the hint at {7} tries, the solution at {10}. Your progress and goal are always included.</p>
        <div class="actions"><button class="btn btn-primary" onclick={saveCx}>Save</button>{#if cx.key_saved || cx.configured}<button class="btn btn-secondary" onclick={clearCx}>Disconnect</button>{/if}</div>
        {#if cxMsg}<p class={cxBad ? "bad" : "ok"} role="status">{cxMsg}</p>{/if}
      {:else if cxMsg}<p class="bad" role="alert">{cxMsg}</p>{:else}<p class="dim">Loading…</p>{/if}
    </section>
  {/if}
</div>
