<script lang="ts">
  import { onMount, tick } from "svelte";
  import { api, message, enc, ApiError } from "../api";
  import { splitLesson, partOf } from "../md";
  import { store } from "../store";
  import Md from "../lib/Md.svelte";
  import Texture from "../lib/Texture.svelte";
  import CodeFolder from "../lib/CodeFolder.svelte";
  import type { Course, Stage, TestResponse, Result } from "../types";
  let { slug, id }: { slug: string; id: string } = $props();

  let course = $state<Course | null>(null);
  let st = $state<Stage | null>(null);
  let err = $state<{ text: string; locked: boolean } | null>(null);
  let tab = $state<"tests" | "notes">("tests");
  let running = $state(false);
  let resp = $state<TestResponse | null>(null);
  let aside: HTMLElement | undefined = $state();
  let runErr = $state("");
  let hint = $state<string | null>(null);
  let files = $state<{ name: string; content: string }[] | null>(null);
  let helpErr = $state("");
  let note = $state("");
  let caught = $state<{ name: string; why: string }[]>([]);
  // set when this run passed the stage: the number passed before it, so the picture can fill the new slice
  let filled = $state<{ from: number } | null>(null);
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
  const passedCount = (c: Course | null) => c?.stages.filter((s) => s.status === "passed").length ?? 0;
  const doneCount = $derived(passedCount(course));
  const part = $derived(course && st ? partOf(course.parts, st.n) : null);
  const idx = $derived(course ? course.stages.findIndex((s) => s.id === id) : -1);
  const nextStage = $derived(course && idx >= 0 ? course.stages[idx + 1] : null);
  const prevStage = $derived(course && idx > 0 ? course.stages[idx - 1] : null);
  const last = $derived(resp ? resp.results[resp.results.length - 1] : st?.last_result && typeof st.last_result === "object" && st.last_result.stage ? st.last_result : null);
  // paths in runner output are shown relative to the learner's folder
  const rel = (t: string) => { const d = course?.solution_dir; return d ? t.split(d + "/").join("").split(d).join(".") : t; };
  // the amber dot: the viewed stage while it is unpassed, else the next unpassed stage
  const youId = $derived(course?.stages.find((s) => s.id === id && s.status !== "passed")?.id ?? course?.stages.find((s) => s.status !== "passed")?.id);
  const checks = $derived(resp && resp.results.length > 1 ? resp.results : []);
  const fromLastRun = $derived(!resp && !!last);
  const used = $derived(st?.attempts ?? 0);
  const ladder = $derived(st?.solution_after ?? 10);
  const passedNow = $derived(!!last && last.passed && !last.error);
  const isPassed = $derived(st?.status === "passed");

  async function run() {
    if (running || !st) return;
    const before = passedCount(course);
    running = true; runErr = ""; resp = null; filled = null;
    try {
      const r = (await api(`/courses/${enc(slug)}/test`, { stage: id })) as TestResponse;
      if (r.stage) st = { ...st, ...r.stage };
      try { course = await api(`/courses/${enc(slug)}`); } catch { /* keep the old list */ }
      resp = r;
      await tick();
      // bring the result to the top of the side column, without moving the page
      if (aside) { const v = aside.querySelector<HTMLElement>(".verdict") ?? aside.querySelector<HTMLElement>(".tabs")!; aside.scrollTop += v.getBoundingClientRect().top - aside.getBoundingClientRect().top - 126; }
      // stacked below 1100px: bring the result under the header
      if (matchMedia("(max-width: 1100px)").matches) { const v = document.querySelector<HTMLElement>(".lesson-aside .verdict"); if (v) window.scrollTo({ top: window.scrollY + v.getBoundingClientRect().top - 76, behavior: "auto" }); }
      const now = passedCount(course);
      if (r.results.length && r.results[r.results.length - 1].passed && now > before) filled = { from: before };
    } catch (e) {
      runErr = e instanceof ApiError && e.status === 0 ? "Cannot reach the Crux server. Check that Crux is still running in its terminal, then try again." : message(e) + (course && !course.solution_dir ? " Start the course first." : "");
    }
    running = false;
  }
  function key(e: KeyboardEvent) { if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && tab !== "notes") { e.preventDefault(); run(); } }
  async function start() { note = ""; try { await api(`/courses/${enc(slug)}/start`, {}); course = await api(`/courses/${enc(slug)}`); } catch (e) { note = message(e); } }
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
  <section class="gate is-small"><div class="gate-text"><a class="link dim" href={"#/c/" + slug}>← Back to the course</a><h1>{err.locked ? "Locked" : "Something went wrong"}</h1><p class={err.locked ? "" : "bad"} role="alert">{err.text}</p></div></section>
{:else if st && course}
  <div class="stagebar">
    <a href={"#/c/" + slug}>{course.title}</a>
    <div class="stage-strip" role="img" aria-label={`${doneCount} of ${total} stages passed`}>
      {#each course.stages as s (s.id)}
        <span class={"dot" + (s.status === "passed" ? " is-done" : s.id === youId ? " is-you" : s.status === "locked" ? " is-locked" : "")}
          class:is-filling={!!filled && s.id === id}></span>
      {/each}
    </div>
    <span class="end">Stage {st.n} of {total}</span>
  </div>

  <div class="lesson">
    <article class="lesson-main">
      <h1 class="lesson-title">{st.title}</h1>
      <p class="lesson-lead">{st.summary}</p>
      {#if parts}
        {#if parts.before}<Md text={parts.before} class="md prose" />{/if}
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
        {#if parts.after}<Md text={parts.after} class="md prose" />{/if}
      {:else}
        <h2 class="section-head">The command</h2>
        <p class="dim">Your program must accept this command. <code>IN</code> and <code>OUT</code> stand for file paths that the tester gives your program.</p>
        <div class="code-sheet"><pre><code>{st.command}</code></pre></div>
      {/if}
      {#if files}
        <section class="solution" bind:this={solBox}><h2 class="section-head">Solution</h2>
          {#if files.length}{#each files as f}<div class="solution-file"><span class="label">{f.name}</span><div class="code-sheet"><pre><code>{f.content}</code></pre></div></div>{/each}{:else}<p class="dim">There are no solution files for this stage yet.</p>{/if}
        </section>
      {/if}
      <div class="pager">
        {#if prevStage}<a class="link dim" href={`#/c/${slug}/s/${prevStage.id}`}>← {prevStage.title}</a>{:else}<span></span>{/if}
        {#if nextStage && nextStage.status !== "locked"}<a class="link dim" href={`#/c/${slug}/s/${nextStage.id}`}>{nextStage.title} →</a>{/if}
      </div>
    </article>

    <aside class="lesson-aside" aria-label="Your work" bind:this={aside}>
      <div class="tabs" role="tablist">
        <button role="tab" type="button" class="tab-btn" aria-selected={tab === "tests"} onclick={() => (tab = "tests")}>Tests</button>
        <button role="tab" type="button" class="tab-btn" aria-selected={tab === "notes"} onclick={() => (tab = "notes")}>Notes</button>
      </div>

      {#if tab === "tests"}
        <div class="run-row">
          <button type="button" class={"btn" + (passedNow ? "" : " btn-primary")} onclick={run} disabled={running} aria-busy={running}>{running ? "Running…" : "Run tests"}</button>
          <span class="kbd-hint">Ctrl Enter</span>
        </div>

        <div class="panel-body">
          {#if running}<p class="dim" role="status">Running. This can take a few seconds.</p>{/if}
          {#if runErr}<div class="fault-box" role="alert"><h3>The tests did not run</h3><p>{runErr}</p></div>{/if}

          <div aria-live="polite" class="result">
            {#if last}
              {#if fromLastRun}<p class="small dim">Last run</p>{/if}
              {#if passedNow && !resp?.regression}
                <Texture slug={slug} progress={total ? doneCount / total : 0} from={filled && total ? filled.from / total : undefined} pitch={8} width={480} height={170} label="Course picture" />
              {/if}
              {#if resp?.regression}
                {@const bad = resp.results.find((r) => !r.passed) ?? last}
                <div class="verdict verdict--bad">
                  <p class="verdict__word">Not yet</p>
                  <p class="verdict__text">Stage {stageOf(bad.stage)?.n}: {stageOf(bad.stage)?.title ?? bad.stage} passed before, but it fails now. Fix it first. This stage was not run, and this run did not use a try.</p>
                </div>
                {@render sheet(bad)}
              {:else if last.error}
                <div class="verdict">
                  <p class="verdict__word">Tester fault</p>
                  <p class="verdict__text">This is a problem in the test, not in your code. It did not use a try. Run the tests again.</p>
                </div>
                {@render sheet(last)}
              {:else if last.passed}
                <div class="verdict verdict--ok">
                  <p class="verdict__word">Passed</p>
                  <p class="verdict__text">Your program gave the right answers.{#if last.duration_ms != null}{" "}Took {(last.duration_ms / 1000).toFixed(1)} s.{/if}</p>
                </div>
                {@render costs(last)}
              {:else}
                <div class={last.needs_record ? "verdict" : "verdict verdict--bad"}>
                  <p class="verdict__word">{last.needs_record ? "Write it down" : "Not yet"}</p>
                  <p class="verdict__text">{rel((last.message || "Your program did not give the right answers.").replace(/`/g, ""))}</p>
                </div>
                {@render sheet(last)}
              {/if}
              {#if checks.length}
                <ul class="checks">
                  {#each checks as r}
                    <li class={r.passed ? "is-pass" : "is-fail"}>
                      {#if r.passed}<svg viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 8.5 6.5 12 13 4.5"/></svg>{:else}<svg viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" aria-hidden="true"><path d="M4 4l8 8M12 4l-8 8"/></svg>{/if}
                      <span>{r.passed ? "Passed" : "Failed"}: stage {stageOf(r.stage)?.n ?? ""} {stageOf(r.stage)?.title ?? r.stage}</span>
                    </li>
                  {/each}
                </ul>
              {/if}
            {/if}
            {#if passedNow && !resp?.regression && nextStage && nextStage.status !== "locked"}
              <a class="btn btn-primary" href={`#/c/${slug}/s/${nextStage.id}`}>Next: {nextStage.title} <span class="arrow" aria-hidden="true">→</span></a>
            {/if}
          </div>

          {#if (passedNow || isPassed) && parts?.explain}
            <div class="explain-box">
              <h3>Before you move on</h3>
              <Md text={parts.explain} class="md is-small" />
              <button type="button" class="btn-outline explain-btn" onclick={() => (tab = "notes")}>Explain it back</button>
            </div>
          {/if}

          <div class="tries">
            <div class="tries-h">
              <h3>{used} {used === 1 ? "try" : "tries"}</h3>
              <div class="pips" aria-label={`${used} failed tries`}>{#each { length: ladder } as _, i}<i class:used={i < used} class:mark={i + 1 === st.hint_after || i + 1 === ladder}></i>{/each}</div>
            </div>
            <p class="small">A try is a failed run after you changed your code. Hint at {st.hint_after}, solution at {st.solution_after}.</p>
            <div class="helprow"><span>Hint</span>{#if hint !== null}<span class="dim">open below</span>{:else if st.hint_available}<button class="btn btn-sm" onclick={showHint}>Show hint</button>{:else}<span class="dim">after {Math.max(0, st.hint_after - used)} more {st.hint_after - used === 1 ? "try" : "tries"}</span>{/if}</div>
            {#if hint !== null}<Md text={hint} class="md hint-body is-small" />{/if}
            <div class="helprow"><span>Solution</span>{#if files}<span class="dim">below the lesson</span>{:else if st.solution_available}<button class="btn btn-sm" onclick={showSolution}>Show solution</button>{:else}<span class="dim">after {Math.max(0, st.solution_after - used)} more {st.solution_after - used === 1 ? "try" : "tries"}</span>{/if}</div>
            {#if caught.length}<p class="small">{caught.length === 1 ? "A deliberately wrong solution" : caught.length + " deliberately wrong solutions"} fail{caught.length === 1 ? "s" : ""} this stage, so the tests are known to catch real mistakes: {caught[0].why}</p>{/if}
            {#if helpErr}<p class="small bad" role="alert">{helpErr}</p>{/if}
          </div>

          {#if course.solution_dir}
            <CodeFolder slug={slug} dir={course.solution_dir} editor={course.editor} />
          {:else}
            <div class="nofolder">
              <p class="small dim">No code folder yet. Start the course first.</p>
              <div class="actions"><button class="btn btn-sm" onclick={start}>Start this course</button></div>
            </div>
          {/if}
          {#if note}<p class="small bad" role="status">{note}</p>{/if}
        </div>
      {:else}
        <div class="panel-body notes">
          <div class="field-block">
            <label for="explain">Explain it back</label>
            {#if parts?.explain}<Md text={parts.explain} class="md is-small prompt" />{:else}<p class="small dim">Write in your own words what this stage does and why it works.</p>{/if}
            <textarea id="explain" class="note-area" bind:value={explain} placeholder="Write it in your own words"></textarea>
          </div>
          <div class="field-block">
            <label for="notes">Notes</label>
            <textarea id="notes" class="note-area" bind:value={notes} placeholder="Anything to remember about this stage"></textarea>
          </div>
          <p class="small dim saved-hint">Saved on this computer.</p>
        </div>
      {/if}
    </aside>
  </div>
{:else}<p class="dim">Loading…</p>{/if}

{#snippet sheet(r: Result)}
  {#if r.expected != null || r.actual != null}
    <div class="sheet">
      {#if r.expected != null}<div class="sheet-row"><span>Expected</span><pre>{rel(String(r.expected))}</pre></div>{/if}
      {#if r.actual != null}<div class="sheet-row is-bad"><span>What your program gave</span><pre>{rel(String(r.actual))}</pre></div>{/if}
    </div>
  {/if}
  {@render costs(r)}
  {#if r.duration_ms != null && !r.passed}<p class="small dim">Took {(r.duration_ms / 1000).toFixed(1)} s.</p>{/if}
{/snippet}

{#snippet costs(r: Result)}
  {#if r.measures?.length}
    <div class="costs">
      <h3>What your design costs</h3>
      <ul>
        {#each r.measures as m}
          {@const over = (m.limit != null && m.value > m.limit) || (m.at_least != null && m.value < m.at_least)}
          <li class:is-over={over}>
            <span class="costs__name">{m.name}</span>
            <span class="costs__value">{m.value.toLocaleString("en-US")} {m.unit}</span>
            <span class="costs__note">{[
              m.limit != null ? `limit ${m.limit.toLocaleString("en-US")}` : m.at_least != null ? `at least ${m.at_least.toLocaleString("en-US")}` : "",
              m.floor ? `floor ${m.floor.toLocaleString("en-US")}, you pay ${(m.value / m.floor).toFixed(1)} times that` : "",
            ].filter(Boolean).join(" · ")}</span>
          </li>
        {/each}
      </ul>
    </div>
  {/if}
{/snippet}
