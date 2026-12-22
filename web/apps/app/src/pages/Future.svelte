<script lang="ts">
  import { onMount } from "svelte";
  import { api, message, enc } from "../api";
  import Md from "../lib/Md.svelte";
  let { slug }: { slug: string } = $props();
  let course = $state<any>(null);
  let err = $state("");
  onMount(async () => { try { course = await api("/courses/" + enc(slug)); } catch (e) { err = message(e); } });
</script>
<div class="page">
  {#if err}<section class="sec"><p class="bad" role="alert">{err}</p></section>
  {:else if course}
    <header class="phead tx-dots"><div><p class="eyebrow"><a href={"#/c/" + slug}>← {course.title}</a></p><h1>Future scope</h1></div></header>
    <div class="doc-body">{#if course.future}<Md text={course.future} class="prose" />{:else}<p class="dim">This course has no future scope page yet.</p>{/if}</div>
  {:else}<section class="sec"><p class="dim">Loading…</p></section>{/if}
</div>
