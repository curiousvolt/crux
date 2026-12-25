<script lang="ts">
  import { onMount } from "svelte";
  import { api, message, enc } from "../api";
  import { partOf } from "../md";
  import type { Course } from "../types";
  import Enrol from "../lib/Enrol.svelte";
  import Texture from "../lib/Texture.svelte";
  let { slug }: { slug: string } = $props();
  let course = $state<Course | null>(null);
  let err = $state("");
  let busy = $state(false);
  let note = $state("");
  let noteBad = $state(true);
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
  async function start() { busy = true; note = ""; try { await api(`/courses/${enc(slug)}/start`, {}); await load(); } catch (e) { noteBad = true; note = message(e); } busy = false; }
  async function open(how: "code" | "folder") {
    note = ""; noteBad = false;
    try { await api(`/courses/${enc(slug)}/open`, { with: how }); note = how === "code" ? "Opened in VS Code." : "Opened the code folder."; }
    catch (e) { noteBad = true; note = `${message(e)} The code folder is ${course?.solution_dir ?? "not set up yet"}.`; }
  }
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
  const progress = $derived(course && course.stages.length ? passed / course.stages.length : 0);
</script>

{#if err}
  <p class="bad" role="alert">{err} <a class="link" href="#/">Back to the library</a></p>
{:else if course}
  <section class="course-hero">
    <div class="course-hero-text">
      <p class="kicker">{course.track} · {course.level} · {course.language}</p>
      <h1 class="course-title">{course.title}</h1>
      <p class="read-lead">{course.summary}</p>
      <p class="progress-line">{passed} of {course.stages.length} stages built</p>
      <div class="actions">
        {#if course.solution_dir}
          {#if current}<a class="btn btn-primary" href={`#/c/${slug}/s/${current.id}`}>{passed ? "Continue" : "Start"} stage {current.n} <span class="arrow" aria-hidden="true">→</span></a>{/if}
          <button class="btn" onclick={() => open("folder")}>Open code folder</button>
          {#if course.editor}<button class="btn btn-quiet" onclick={() => open("code")}>Open in VS Code</button>{/if}
        {:else}
          <button class="btn btn-primary" onclick={start} disabled={busy}>Start this course</button>
          {#if current}<a class="btn btn-quiet" href={`#/c/${slug}/s/${current.id}`}>Read stage {current.n}</a>{/if}
        {/if}
      </div>
      {#if note}<p class="small" class:bad={noteBad} role="status">{note}</p>{/if}
      <p class="course-meta">{#if course.solution_dir}<code class="path" title={course.solution_dir}>{course.solution_dir}</code>{:else}<span>No code folder yet. Starting sets one up for you.</span>{/if}{#each course.checked_against as t}<span>checked against {t}</span>{/each}{#if course.future}<a href={`#/c/${slug}/future`}>Future scope →</a>{/if}</p>
      <div class="quiet-toggle"><Enrol {slug} enrolled={course.enrolled} onchange={(v) => (course!.enrolled = v)} /></div>
    </div>
    <div class="pic-wrap"><Texture slug={slug} progress={course.enrolled ? progress : undefined} width={600} height={460} label={course.title} /></div>
  </section>

  {#each groups as g}
    <section class="part">
      <div class="part-head">
        <h2>{g.title}</h2>
        <p>{g.stages.length} {g.stages.length === 1 ? "stage" : "stages"}{hoursOf(g.title) ? ` · about ${hoursOf(g.title)} h` : ""}</p>
      </div>
      <ol class="stage-list">
        {#each g.stages as s}
          {#if s.status === "locked"}
            <li class="stage-item is-locked">
              <div class="stage-row">
                <span class="mark is-locked"></span>
                <span class="num">{String(s.n).padStart(2, "0")}</span>
                <div><h3>{s.title}</h3><p>{s.summary}</p></div>
                <span class="end" aria-label="Locked"><svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true"><rect x="3.5" y="7" width="9" height="6.5" rx="1"/><path d="M5.5 7V5a2.5 2.5 0 0 1 5 0v2"/></svg></span>
              </div>
            </li>
          {:else}
            <li class="stage-item">
              <a href={`#/c/${slug}/s/${s.id}`}>
                <span class={"mark" + (s.status === "passed" ? " is-done" : s.status === "current" ? " is-you" : "")}></span>
                <span class="num">{String(s.n).padStart(2, "0")}</span>
                <div><h3>{s.title}</h3><p>{s.summary}</p></div>
                {#if s.status === "passed"}<span class="end">Passed</span>{:else if s.status === "current"}<span class="btn btn-sm">Continue</span>{:else}<span class="end">{s.attempts ? `${s.attempts} ${s.attempts === 1 ? "try" : "tries"}` : ""}</span>{/if}
              </a>
            </li>
          {/if}
        {/each}
      </ol>
    </section>
  {/each}

  {#if course.stages.length && passed === course.stages.length}
    <section class="course-end">
      <h2>Course complete</h2>
      <p>Every stage passes. Save your badge: a dot picture drawn from a hash of your build log.</p>
      <div class="actions"><button class="btn" onclick={badge}>Save badge</button></div>
      {#if badgeMsg}<p class="trust-note" role="status">{badgeMsg}</p>{/if}
    </section>
  {/if}

  {#if trust && trust.broken_versions.length}
    <section class="course-end">
      <h2>Can you trust the tests?</h2>
      <p><b>{trust.broken_versions.length}</b> deliberately wrong solutions. The reference solution passes every stage. Each wrong one is built to fail at one stage, and the tests catch it.</p>
    </section>
  {/if}
{:else}<p class="dim">Loading…</p>{/if}
