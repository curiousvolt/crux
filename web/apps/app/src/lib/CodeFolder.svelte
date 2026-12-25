<script lang="ts">
  import { api, message, enc } from "../api";
  import Copy from "./Copy.svelte";
  let { slug, dir, editor }: { slug: string; dir: string; editor: boolean } = $props();
  let status = $state("");
  let bad = $state(false);
  let busy = $state<"" | "code" | "folder">("");
  async function open(how: "code" | "folder") {
    busy = how; bad = false;
    status = how === "code" ? "Opening in VS Code…" : "Opening the code folder…";
    try { await api(`/courses/${enc(slug)}/open`, { with: how }); status = how === "code" ? "Opened in VS Code." : "Opened the code folder."; }
    catch (e) { bad = true; status = `${message(e)} The code folder is ${dir}.`; }
    busy = "";
  }
</script>

<div class="codefolder">
  <div class="cf-actions">
    <button type="button" class="btn-outline" onclick={() => open("folder")} disabled={!!busy} aria-busy={busy === "folder"}>
      <svg viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round" aria-hidden="true"><path d="M2 4.5a1 1 0 0 1 1-1h3.2l1.4 1.5H13a1 1 0 0 1 1 1V12a1 1 0 0 1-1 1H3a1 1 0 0 1-1-1z"/></svg>
      <span>Open folder</span>
    </button>
    {#if editor}
      <button type="button" class="btn-outline" onclick={() => open("code")} disabled={!!busy} aria-busy={busy === "code"}>
        <svg viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5.5 4 2 8l3.5 4M10.5 4 14 8l-3.5 4M9 2.8 7 13.2"/></svg>
        <span>Open in VS Code</span>
      </button>
    {/if}
  </div>
  <div class="cf-path">
    <code title={dir}>{dir}</code>
    <Copy text={dir} />
  </div>
  {#if status}<p class="small cf-status" class:bad role="status">{status}</p>{/if}
</div>
