<script lang="ts">
  import { onMount } from "svelte";
  import { api, message, enc, ApiError } from "../api";
  import { splitLesson, partOf, esc } from "../md";
  import { store } from "../store";
  import Md from "../lib/Md.svelte";
  import type { Course, Stage, TestResponse, Result } from "../types";
  let { slug, id }: { slug: string; id: string } = $props();

  let course = $state<Course | null>(null);
  let st = $state<Stage | null>(null);
  let err = $state<{ text: string; locked: boolean } | null>(null);
  let tab = $state<"tests" | "notes">("tests");
  let running = $state(false);
  let resp = $state<TestResponse | null>(null);
  let runErr = $state("");
  let hint = $state<string | null>(null);
  let files = $state<{ name: string; content: string }[] | null>(null);
  let helpErr = $state("");
  let note = $state("");
  let caught = $state<{ name: string; why: string }[]>([]);
  $effect(() => { const want = id; api("/catalog").then((c) => { if (want === id) caught = (c.courses.find((x: any) => x.slug === slug)?.trust.broken_versions ?? []).filter((b: any) => b.fails_stage === id); }).catch(() => { caught = []; }); });
  let notes = $state(store.get(`notes:${slug}:${id}`));
  let explain = $state(store.get(`explain:${slug}:${id}`));
  let solBox: HTMLElement | undefined = $state();

  async function load() {
    const [c, s] = await Promise.allSettled([api(`/courses/${enc(slug)}`), api(`/courses/${enc(slug)}/stages/${enc(id)}`)]);
    if (c.status === "rejected") { err = { text: message(c.reason), locked: false }; return; }
    course = c.value;
    if (s.status === "rejected") { const e = s.reason as ApiError; err = { text: e.status === 403 ? "That stage is locked. Pass the stage before it first." : message(e), locked: e.status === 403 }; return; }
    st = s.value;
    document.title = `Stage ${st!.n}: ${st!.title} · Crux`;
  }
  onMount(() => { load(); });
  $effect(() => { store.set(`notes:${slug}:${id}`, notes); });
  $effect(() => { store.set(`explain:${slug}:${id}`, explain); });

  const parts = $derived(st?.lesson ? splitLesson(st.lesson) : null);
  const total = $derived(course?.stages.length ?? 0);
  const part = $derived(course && st ? partOf(course.parts, st.n) : null);
  const idx = $derived(course ? course.stages.findIndex((s) => s.id === id) : -1);
  const nextStage = $derived(course && idx >= 0 ? course.stages[idx + 1] : null);
  const prevStage = $derived(course && idx > 0 ? course.stages[idx - 1] : null);
  const railGroups = $derived.by(() => {
    const out: { title: string; stages: Course["stages"] }[] = [];
    for (const s of course?.stages ?? []) {
      const t = partOf(course!.parts, s.n) ?? "Stages";
      if (!out.length || out[out.length - 1].title !== t) out.push({ title: t, stages: [] });
      out[out.length - 1].stages.push(s);
    }
    return out;
  });
  const last = $derived(resp ? resp.results[resp.results.length - 1] : st?.last_result && typeof st.last_result === "object" && st.last_result.stage ? st.last_result : null);
  const earlier = $derived(resp ? resp.results.slice(0, -1) : []);
  const fromLastRun = $derived(!resp && !!last);
  const used = $derived(st?.attempts ?? 0);
  const ladder = $derived(st?.solution_after ?? 10);

  async function run() {
    if (running || !st) return;
    running = true; runErr = ""; resp = null;
    try {
      const r = (await api(`/courses/${enc(slug)}/test`, { stage: id })) as TestResponse;
      if (r.stage) st = { ...st, ...r.stage };
      try { course = await api(`/courses/${enc(slug)}`); } catch { /* keep the old list */ }
      resp = r;
    } catch (e) {
      runErr = e instanceof ApiError && e.status === 0 ? "Cannot reach the Crux server. Check that Crux is still running in its terminal, then try again." : message(e) + (course && !course.solution_dir ? " Start the course first." : "");
    }
    running = false;
  }
  function key(e: KeyboardEvent) { if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && tab !== "notes") { e.preventDefault(); run(); } }
  async function start() { note = ""; try { await api(`/courses/${enc(slug)}/start`, {}); course = await api(`/courses/${enc(slug)}`); } catch (e) { note = message(e); } }
  async function open(how: "code" | "folder") { note = ""; try { await api(`/courses/${enc(slug)}/open`, { with: how }); } catch (e) { note = message(e); } }
  async function showHint() {
    helpErr = "";
    try { hint = (await api(`/courses/${enc(slug)}/stages/${enc(id)}/hint`)).hint?.trim() || "There is no hint written for this stage yet."; } catch (e) { helpErr = message(e); }
  }
  async function showSolution() {
    helpErr = "";
    try { files = (await api(`/courses/${enc(slug)}/stages/${enc(id)}/solution`)).files ?? []; queueMicrotask(() => solBox?.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" })); } catch (e) { helpErr = message(e); }
  }
  const stageOf = (sid: string) => course?.stages.find((s) => s.id === sid);
</script>

<svelte:window onkeydown={key} />

{#if err}
  <div class="page"><p class="eyebrow"><a href={"#/c/" + slug}>← Back to the course</a></p><h1>{err.locked ? "Locked" : "Something went wrong"}</h1><p class={err.locked ? "" : "bad"} role="alert">{err.text}</p></div>
{:else if st && course}
  <div class="work">
    <nav class="rail" aria-label="Stages">
      <a class="rail-title" href={"#/c/" + slug}><b>{course.title.replace(/^Build (a |an |your own )?/, "")}</b><span class="mono">{course.stages.filter((s) => s.status === "passed").length} of {total} done · {course.language}</span></a>
      {#each railGroups as g}
        <h6>{g.title}</h6>
        {#each g.stages as s}
          {#if s.status === "locked"}<span class="it lock"><b>{String(s.n).padStart(2, "0")}</b>{s.title}</span>
          {:else}<a class="it" class:on={s.id === id} class:ok={s.status === "passed"} href={`#/c/${slug}/s/${s.id}`} aria-current={s.id === id ? "page" : undefined}><b>{String(s.n).padStart(2, "0")}</b>{s.title}</a>{/if}
        {/each}
      {/each}
    </nav>

    <article class="doc">
      <p class="eyebrow">{part ? part + " · " : ""}Stage {String(st.n).padStart(2, "0")} of {total}</p>
      <h1>{st.title}</h1>
      <p class="lead">{st.summary}</p>
      {#if parts}
        {#if parts.before}<Md text={parts.before} class="prose" />{/if}
      {:else}
        <p class="dim">The lesson for this stage is not written yet. The reading and the tests still work.</p>
      {/if}
      <section class="reading">
        <h2>Read first</h2>
        {#if st.reading.length}
          <ul>{#each st.reading as r}<li><a href={r.url} target="_blank" rel="noopener noreferrer">{r.title} ↗</a><p>{r.where}</p></li>{/each}</ul>
        {:else}<p class="dim">No reading for this stage.</p>{/if}
      </section>
      {#if parts}
        {#if parts.after}<Md text={parts.after} class="prose" />{/if}
      {:else}
        <h2>The command</h2><p>Your program must accept this command. <code>IN</code> and <code>OUT</code> stand for file paths that the tester gives your program.</p><pre><code>{st.command}</code></pre>
      {/if}
      {#if files}
        <section class="solution" bind:this={solBox}><h2>Solution</h2>
          {#if files.length}{#each files as f}<div class="file"><div class="name">{f.name}</div><pre><code>{f.content}</code></pre></div>{/each}{:else}<p class="dim">There are no solution files for this stage yet.</p>{/if}
        </section>
      {/if}
      <div class="pager">
        {#if prevStage}<a class="btn btn-secondary" href={`#/c/${slug}/s/${prevStage.id}`}>← {prevStage.title}</a>{:else}<span></span>{/if}
        {#if nextStage && nextStage.status !== "locked"}<a class="btn btn-primary" href={`#/c/${slug}/s/${nextStage.id}`}>Next: {nextStage.title} →</a>{/if}
      </div>
    </article>

    <aside class="panel" aria-label="Your work">
      <div class="runbar">
        <button type="button" class="btn btn-primary run" onclick={run} disabled={running} aria-busy={running}>{running ? "Running…" : "Run tests"} <span aria-hidden="true">→</span></button>
        <span class={"status " + st.status}>{st.status === "passed" ? "passed" : st.status === "current" ? "in progress" : "locked"}</span>
      </div>
      <p class="hint-k mono"><kbd>Ctrl</kbd> + <kbd>Enter</kbd> runs the tests</p>
      <div class="tabs" role="tablist">
        <button role="tab" aria-selected={tab === "tests"} class:on={tab === "tests"} onclick={() => (tab = "tests")}>Tests</button>
        <button role="tab" aria-selected={tab === "notes"} class:on={tab === "notes"} onclick={() => (tab = "notes")}>Notes</button>
      </div>

      {#if tab === "tests"}
        <div class="tab">
          <div class="code">
            {#if course.solution_dir}
              <span class="label">Your code</span><code class="path" title={course.solution_dir}>{course.solution_dir}</code>
              <div class="actions"><button class="btn btn-secondary s" onclick={() => open("folder")}>Open folder</button>{#if course.editor}<button class="btn btn-secondary s" onclick={() => open("code")}>VS Code</button>{/if}</div>
            {:else}
              <p><b>No code folder yet.</b> Start the course first.</p><button class="btn btn-accent s" onclick={start}>Start this course</button>
            {/if}
            {#if note}<p class="bad small" role="alert">{note}</p>{/if}
          </div>

          {#if running}<p class="running" role="status"><i class="dot"></i>Running. This can take a few seconds.</p>{/if}
          {#if runErr}<div class="result fault" role="alert"><h3>The tests did not run</h3><p>{runErr}</p></div>{/if}
          <div aria-live="polite">
            {#if last}
              {#if fromLastRun}<p class="label">Last run</p>{/if}
              {#if resp?.regression}
                {@const bad = resp.results.find((r) => !r.passed) ?? last}
                <div class="result fail"><h3>An earlier stage no longer passes</h3><p>Stage {stageOf(bad.stage)?.n}: {stageOf(bad.stage)?.title ?? bad.stage} passed before, but it fails now. Fix it first. This stage was not run, and this run did not use a try.</p>{@render detail(bad)}</div>
              {:else if last.error}
                <div class="result fault"><h3>The tester has a fault</h3><p>This is a problem in the test, not in your code. It did not use a try. Run the tests again.</p>{@render detail(last)}</div>
              {:else if last.passed}
                <div class="result pass"><h3>Passed</h3><p>Your program gave the right answers.{#if last.duration_ms != null} <span class="dim">Took {(last.duration_ms / 1000).toFixed(1)} s.</span>{/if}</p></div>
              {:else}
                <div class="result fail"><h3>Failed</h3>{@render detail(last)}</div>
              {/if}
              {#if earlier.length}<ul class="earlier">{#each earlier as r}<li class={r.passed ? "ok" : "bad"}>{r.passed ? "Passed" : "Failed"}: stage {r.stage}</li>{/each}</ul>{/if}
              {#if resp?.unlocked && nextStage}<a class="btn btn-accent block" href={`#/c/${slug}/s/${resp.unlocked}`}>Unlocked: stage {stageOf(resp.unlocked)?.n} →</a>{/if}
            {/if}
          </div>

          <div class="ladder">
            <div class="ladder-h"><span class="label">Tries</span><span class="mono dim">{used} of {ladder}</span></div>
            <div class="dots" aria-label={`${used} failed tries`}>{#each { length: ladder } as _, i}<i class:used={i < used} class:mark={i + 1 === st.hint_after || i + 1 === ladder}></i>{/each}</div>
            <p class="dim small">A try is a failed run after you changed your code. Hint at {st.hint_after}, solution at {st.solution_after}.</p>
            <div class="helprow"><span>Hint</span>{#if hint !== null}<span class="dim">open</span>{:else if st.hint_available}<button class="btn btn-secondary s" onclick={showHint}>Show hint</button>{:else}<span class="dim">after {Math.max(0, st.hint_after - used)} more {st.hint_after - used === 1 ? "try" : "tries"}</span>{/if}</div>
            {#if hint !== null}<Md text={hint} class="hint" />{/if}
            <div class="helprow"><span>Solution</span>{#if files}<span class="dim">below the lesson</span>{:else if st.solution_available}<button class="btn btn-secondary s" onclick={showSolution}>Show solution</button>{:else}<span class="dim">after {Math.max(0, st.solution_after - used)} more {st.solution_after - used === 1 ? "try" : "tries"}</span>{/if}</div>
            {#if caught.length}<p class="trust small"><span class="mono">✓ tested</span> {caught.length === 1 ? "A deliberately wrong solution" : caught.length + " deliberately wrong solutions"} fail{caught.length === 1 ? "s" : ""} this stage, so the tests are known to catch real mistakes: {caught[0].why}</p>{/if}
            {#if helpErr}<p class="bad small" role="alert">{helpErr}</p>{/if}
          </div>
        </div>
      {:else}
        <div class="tab">
          <label class="label" for="explain">Explain it back</label>
          {#if parts?.explain}<Md text={parts.explain} class="small" />{:else}<p class="small">Write in your own words what this stage does and why it works.</p>{/if}
          <textarea id="explain" bind:value={explain} placeholder="Your answer"></textarea>
          <label class="label" for="notes">Notes</label>
          <textarea id="notes" bind:value={notes} placeholder="Anything to remember"></textarea>
          <p class="dim small">Notes and answers are saved in this browser only.</p>
        </div>
      {/if}
    </aside>
  </div>
{:else}<div class="page"><p class="dim">Loading…</p></div>{/if}

{#snippet detail(r: Result)}
  {#if r.message}<p>{r.message}</p>{/if}
  {#if r.expected != null || r.actual != null}
    <div class="diff">
      {#if r.expected != null}<span class="label">Expected</span><pre>{r.expected}</pre>{/if}
      {#if r.actual != null}<span class="label">What your program gave</span><pre>{r.actual}</pre>{/if}
    </div>
  {/if}
  {#if r.duration_ms != null}<p class="dim small">Took {(r.duration_ms / 1000).toFixed(1)} s.</p>{/if}
{/snippet}
