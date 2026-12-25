<script lang="ts">
  import { onMount } from "svelte";
  import { api, message, enc } from "../api";
  import Md from "../lib/Md.svelte";
  let { slug }: { slug: string } = $props();
  let course = $state<any>(null);
  let err = $state("");
  onMount(async () => { try { course = await api("/courses/" + enc(slug)); } catch (e) { err = message(e); } });
</script>
<header class="prog-head">
  <div>
    {#if course}<p class="kicker"><a class="link dim" href={"#/c/" + slug}>← {course.title}</a></p>{/if}
    <h1 class="course-title">Future scope</h1>
  </div>
</header>
{#if err}<p class="bad" role="alert">{err}</p>
{:else if course}
  <div class="future">{#if course.future}<Md text={course.future} class="md prose" />{:else}<p class="dim">This course has no future scope page yet.</p>{/if}</div>
{:else}<p class="dim">Loading…</p>{/if}
