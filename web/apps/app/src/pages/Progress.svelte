<script lang="ts">
  import { onMount } from "svelte";
  import { api, message, enc } from "../api";
  import type { CourseCard } from "../types";
  import Texture from "../lib/Texture.svelte";
  interface Stats {
    streak: number; best_streak: number; days: string[];
    passed: { course: string; stage: string; title: string; n: number; passed_at: string }[];
    milestones: { title: string; earned: boolean }[]; courses: { course: string; title: string; earned: boolean }[];
  }
  let courses = $state<CourseCard[] | null>(null);
  let stats = $state<Stats | null>(null);
  // per-course detail, for each stage's tries
  let details = $state<Record<string, any>>({});
  let err = $state("");
  let note = $state("");
  onMount(async () => {
    try {
      courses = (await api("/courses")).courses as CourseCard[];
      stats = await api("/stats");
      const started = (courses ?? []).filter((c) => c.enrolled);
      const got = await Promise.all(started.map((c) => api("/courses/" + enc(c.slug)).catch(() => null)));
      details = Object.fromEntries(started.map((c, i) => [c.slug, got[i]]).filter(([, d]) => d));
    } catch (e) { err = message(e); }
  });
  const enrolled = $derived(courses?.filter((c) => c.enrolled) ?? []);
  const waiting = $derived(courses?.filter((c) => !c.enrolled) ?? []);
  const done = $derived(courses?.reduce((n, c) => n + c.stages_passed, 0) ?? 0);
  // the course to carry on with: the most recently passed one, else the first you are working on
  const feature = $derived(enrolled.find((c) => c.stages_passed > 0 && c.stages_passed < c.stages_total) ?? enrolled[0]);
  const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  // the last 12 weeks, oldest first
  const calendar = $derived(Array.from({ length: 84 }, (_, i) => { const d = new Date(); d.setDate(d.getDate() - 83 + i); return { day: iso(d), on: stats?.days.includes(iso(d)) ?? false }; }));
  const when = (stamp: string) => { if (!stamp) return ""; const d = new Date(stamp); return `${d.getDate()} ${d.toLocaleString(undefined, { month: "short" })}`; };
  const titleOf = (slug: string) => courses?.find((c) => c.slug === slug)?.title ?? slug;
  const tries = (course: string, stage: string) => details[course]?.stages?.find((s: any) => s.id === stage)?.attempts ?? 0;
  const started = $derived(feature ? [feature, ...enrolled.filter((c) => c !== feature)] : []);
  const share = (c: CourseCard) => (c.stages_total ? c.stages_passed / c.stages_total : 0);
  async function badge(slug: string) {
    note = "";
    try {
      const b = await api(`/buildlog/${enc(slug)}`);
      const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([b.svg], { type: "image/svg+xml" })); a.download = `crux-${slug}.svg`; a.click(); URL.revokeObjectURL(a.href);
    } catch (e) { note = message(e); }
  }
</script>

<section class="prog-head">
  <div>
    <h1>{done === 0 ? "Nothing built yet" : `${done} ${done === 1 ? "stage" : "stages"} built`}</h1>
  </div>
  {#if stats}<p class="side">{stats.streak} {stats.streak === 1 ? "day" : "days"} in a row, best {stats.best_streak}. {stats.days.length} active {stats.days.length === 1 ? "day" : "days"}. Your progress is a plain file on this computer.</p>{/if}
</section>

{#if err}<p class="bad" role="alert">{err}</p>
{:else if courses && stats}
  {#each started as c (c.slug)}
    <section class="feature">
      <div class="feature-text">
        <h2>{c.title}</h2>
        <p>{c.stages_passed} of {c.stages_total} stages built</p>
        <a class="btn btn-primary" href={"#/c/" + c.slug}>Continue <span class="arrow" aria-hidden="true">→</span></a>
      </div>
      <div class="pic-wrap"><Texture slug={c.slug} progress={share(c)} width={480} height={300} label={c.title} /></div>
    </section>
  {/each}

  <section class="block">
    <div class="block-head"><h2>Last 12 weeks</h2><span class="dim">{stats.days.length} active {stats.days.length === 1 ? "day" : "days"}</span></div>
    <div class="cal">{#each calendar as c}<i class:on={c.on} title={c.day}></i>{/each}</div>
  </section>


  {#if stats.passed.length}
    <section class="block">
      <div class="block-head"><h2>Passed stages</h2><span class="dim">{stats.passed.length}</span></div>
      <div class="scroll"><table class="table">
        <thead><tr><th>Stage</th><th>Course</th><th class="num">Tries</th><th class="num">Passed</th></tr></thead>
        <tbody>
          {#each stats.passed as p}
            <tr><td><a href={`#/c/${p.course}/s/${p.stage}`}>{p.title}</a></td><td class="dim">{titleOf(p.course)}</td><td class="num">{tries(p.course, p.stage)}</td><td class="num">{when(p.passed_at)}</td></tr>
          {/each}
        </tbody>
      </table></div>
    </section>
  {/if}

  <section class="block">
    <div class="block-head"><h2>Badges</h2><span class="dim">{[...stats.milestones, ...stats.courses].filter((b) => b.earned).length} earned</span></div>
    <div class="badges">
      {#each stats.milestones as m}<span class="badge" class:earned={m.earned}>{m.earned ? "✓ " : ""}{m.title}</span>{/each}
      {#each stats.courses as c}
        {#if c.earned}<button type="button" class="badge earned" onclick={() => badge(c.course)}>✓ {c.title} · save</button>
        {:else}<span class="badge">{c.title}</span>{/if}
      {/each}
    </div>
    {#if note}<p class="small bad" role="alert">{note}</p>{/if}
  </section>

  {#if waiting.length}
    <section class="block">
      <div class="block-head"><h2>Waiting for you</h2></div>
      <div class="tiles">
        {#each waiting.slice(0, 6) as c (c.slug)}
          <a class="tile" href={"#/c/" + c.slug}>
            <Texture slug={c.slug} progress={0} width={240} height={240} label={c.title} />
            <h3>{c.title}</h3>
            <p>Not started</p>
          </a>
        {/each}
      </div>
      <a class="see-all" href="#/courses">
        <span><span class="see-all__title">See every course</span><span class="see-all__sub">{waiting.length > 6 ? "More are waiting for you" : "New ones are being added"}</span></span>
        <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 10h11M11 5l5 5-5 5"/></svg>
      </a>
    </section>
  {/if}
{:else}<p class="dim">Loading…</p>{/if}
