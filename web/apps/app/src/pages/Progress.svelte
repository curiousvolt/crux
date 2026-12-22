<script lang="ts">
  import { onMount } from "svelte";
  import { api, message } from "../api";
  import type { CourseCard } from "../types";
  let courses = $state<CourseCard[] | null>(null);
  let err = $state("");
  onMount(async () => { try { courses = (await api("/courses")).courses; } catch (e) { err = message(e); } });
  const total = $derived(courses?.reduce((n, c) => n + c.stages_total, 0) ?? 0);
  const done = $derived(courses?.reduce((n, c) => n + c.stages_passed, 0) ?? 0);
</script>
<div class="page">
  <h1>Progress</h1>
  {#if err}<p class="bad" role="alert">{err}</p>
  {:else if courses}
    <p class="sub mono">{done} of {total} stages passed</p>
    <div class="list wide">
      {#each courses as c}
        <a class="row" href={"#/c/" + c.slug}>
          <div><h4>{c.title}</h4><div class="bar" aria-hidden="true">{#each { length: c.stages_total } as _, i}<i class:ok={i < c.stages_passed}></i>{/each}</div></div>
          <span class="mono dim">{c.stages_passed} / {c.stages_total}</span>
        </a>
      {/each}
    </div>
  {:else}<p class="dim">Loading…</p>{/if}
</div>
