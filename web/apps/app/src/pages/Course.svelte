<script lang="ts">
  import { onMount } from "svelte";
  import { api, message, enc } from "../api";
  import { partOf } from "../md";
  import type { Course } from "../types";
  import Enrol from "../lib/Enrol.svelte";
  let { slug }: { slug: string } = $props();
  let course = $state<Course | null>(null);
  let err = $state("");
  let busy = $state(false);
  let note = $state("");
  let trust = $state<{ reference_stages: number; broken_versions: { name: string; fails_stage: string; why: string }[] } | null>(null);
  let badgeMsg = $state("");
  async function loadTrust() { try { trust = ((await api("/catalog")).courses as any[]).find((c) => c.slug === slug)?.trust ?? null; } catch { trust = null; } }
  async function badge() {
    badgeMsg = "";
    try {
      const b = await api(`/buildlog/${enc(slug)}`);
      const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([b.svg], { type: "image/svg+xml" })); a.download = `crux-${slug}.svg`; a.click(); URL.revokeObjectURL(a.href);
      badgeMsg = `Saved crux-${slug}.svg. Check it with: python cli/crux.py verify crux-${slug}.svg`;
    } catch (e) { badgeMsg = message(e); }
  }
  const load = async () => { try { course = await api("/courses/" + enc(slug)); } catch (e) { err = message(e); } };
  onMount(() => { load(); loadTrust(); });
  async function start() { busy = true; note = ""; try { await api(`/courses/${enc(slug)}/start`, {}); await load(); } catch (e) { note = message(e); } busy = false; }
  async function open(how: "code" | "folder") { note = ""; try { await api(`/courses/${enc(slug)}/open`, { with: how }); } catch (e) { note = message(e); } }
  const groups = $derived.by(() => {
    const out: { title: string; stages: Course["stages"] }[] = [];
    for (const s of course?.stages ?? []) {
      const t = partOf(course!.parts, s.n) ?? "Stages";
      if (!out.length || out[out.length - 1].title !== t) out.push({ title: t, stages: [] });
      out[out.length - 1].stages.push(s);
    }
    return out;
  });
  const hoursOf = (t: string) => course?.parts.find((p) => p.title === t)?.hours;
  const passed = $derived(course?.stages.filter((s) => s.status === "passed").length ?? 0);
  const current = $derived(course?.stages.find((s) => s.status === "current"));
</script>

<div class="page two">
  {#if err}<p class="bad" role="alert">{err} <a href="#/">Back to the library</a></p>
  {:else if course}
    <div class="main">
      <header class="phead tx-dots"><div>
      <p class="eyebrow">{course.track} · {course.level} · {course.language}</p>
      <h1>{course.title}</h1>
      <p class="lead">{course.summary}</p>
      <div class="facts">{#each course.checked_against as t}<span class="tag">checked against {t}</span>{/each}{#if course.future}<a class="tag" href={`#/c/${slug}/future`}>future scope →</a>{/if}</div>
      </div></header>
      {#each groups as g}
        <section class="part"><h3 class="part-h"><span>{g.title}</span><span>{g.stages.length} {g.stages.length === 1 ? "stage" : "stages"}{hoursOf(g.title) ? ` · about ${hoursOf(g.title)} h` : ""}</span></h3>
          <div class="list">
            {#each g.stages as s}
              {#if s.status === "locked"}
                <div class="row locked"><b class="mono">{String(s.n).padStart(2, "0")}</b><div><h4>{s.title}</h4><p>{s.summary}</p></div><span class="mono dim">locked</span></div>
              {:else}
                <a class="row" href={`#/c/${slug}/s/${s.id}`}>
                  <b class="mono">{String(s.n).padStart(2, "0")}</b>
                  <div><h4>{s.title}</h4><p>{s.summary}</p></div>
                  <span class={"st " + s.status}>{s.status === "passed" ? "✓ passed" : s.attempts ? `${s.attempts} ${s.attempts === 1 ? "try" : "tries"}` : "current"}</span>
                </a>
              {/if}
            {/each}
          </div>
        </section>
      {/each}
    </div>
    <aside class="side">
      <div class="box">
        <h4>Progress</h4>
        <Enrol {slug} enrolled={course.enrolled} onchange={(v) => (course!.enrolled = v)} />
        <p><b class="big2">{passed}</b> <span class="dim">of {course.stages.length} stages passed</span></p>
        {#if current}<a class="btn btn-primary" href={`#/c/${slug}/s/${current.id}`}>{passed ? "Continue" : "Start"} stage {current.n} →</a>{/if}
      </div>
      {#if course.stages.length && passed === course.stages.length}
        <div class="box tx-dots"><h4>Course complete</h4><p>Every stage passes. Save your badge: a dot picture drawn from a hash of your build log.</p>
          <button class="btn btn-accent" onclick={badge}>Save badge</button>{#if badgeMsg}<p class="small" role="status">{badgeMsg}</p>{/if}</div>
      {/if}
      {#if trust && trust.broken_versions.length}
        <div class="box"><h4>Can you trust the tests?</h4>
          <p><b class="big2">{trust.broken_versions.length}</b> <span class="dim">deliberately wrong solutions</span></p>
          <p class="small">The reference solution passes every stage. Each wrong one is built to fail at one stage, and the tests catch it.</p></div>
      {/if}
      <div class="box">
        <h4>Your code</h4>
        {#if course.solution_dir}
          <code class="path" title={course.solution_dir}>{course.solution_dir}</code>
          <div class="actions"><button class="btn btn-secondary" onclick={() => open("folder")}>Open folder</button>{#if course.editor}<button class="btn btn-secondary" onclick={() => open("code")}>Open in VS Code</button>{/if}</div>
        {:else}
          <p>No code folder yet. Starting sets one up for you.</p>
          <button class="btn btn-accent" onclick={start} disabled={busy}>Start this course</button>
        {/if}
        {#if note}<p class="bad" role="alert">{note}</p>{/if}
      </div>
    </aside>
  {:else}<p class="dim">Loading…</p>{/if}
</div>
