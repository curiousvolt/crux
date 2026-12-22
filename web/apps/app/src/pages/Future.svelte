<script lang="ts">
  import { onMount } from "svelte";
  import { api, message, enc } from "../api";
  import Md from "../lib/Md.svelte";
  let { slug }: { slug: string } = $props();
  let course = $state<any>(null);
  let err = $state("");
  onMount(async () => { try { course = await api("/courses/" + enc(slug)); } catch (e) { err = message(e); } });
</script>
<div class="page prosepage">
  {#if err}<p class="bad" role="alert">{err}</p>
  {:else if course}
    <p class="eyebrow"><a href={"#/c/" + slug}>← {course.title}</a></p>
    <h1>Future scope</h1>
    {#if course.future}<Md text={course.future} class="prose" />{:else}<p class="dim">This course has no future scope page yet.</p>{/if}
  {:else}<p class="dim">Loading…</p>{/if}
</div>
