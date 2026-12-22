<script lang="ts">
  import { onMount } from "svelte";
  import { api, message } from "../api";
  import Md from "../lib/Md.svelte";
  let guide = $state<string | null>(null);
  let err = $state("");
  onMount(async () => { try { guide = (await api("/guide")).guide; } catch (e) { err = message(e); } });
</script>
<div class="page prosepage">
  <p class="eyebrow">Guide</p>
  {#if err}<p class="bad" role="alert">{err}</p>{:else if guide !== null}<Md text={guide} class="prose" />{:else}<p class="dim">Loading…</p>{/if}
</div>
