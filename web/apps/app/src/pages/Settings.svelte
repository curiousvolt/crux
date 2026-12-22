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

<div class="page narrow">
  <h1>Settings</h1>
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
    <section class="group"><h3>Cruxie</h3><p class="dim">Connect a model so Cruxie can answer. This is set up in the next release of the app.</p></section>
  {/if}
</div>
