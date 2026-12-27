<script lang="ts">
  // The Progress page's badges: course medallions, milestone emblems, and the next one to earn.
  import { api, message, enc } from "../api";
  import Medal from "./Medal.svelte";
  import Emblem from "./Emblem.svelte";
  import type { CourseCard } from "../types";
  interface Stats {
    streak: number; best_streak: number;
    passed: { course: string; passed_at: string }[];
    milestones: { title: string; earned: boolean }[];
    courses: { course: string; title: string; earned: boolean }[];
  }
  let { stats, courses, enrolledOnly = true }: { stats: Stats; courses: CourseCard[]; enrolledOnly?: boolean } = $props();
  let note = $state("");

  // the milestones, in the order the server lists them; count() gives what the learner has so far
  const MILESTONES = [
    { title: "First stage", kind: "single", need: 1, unit: "stage", what: "Pass any stage.", count: (s: Stats) => s.passed.length },
    { title: "10 stages", kind: "ten", need: 10, unit: "stages", what: "Pass 10 stages, in any course.", count: (s: Stats) => s.passed.length },
    { title: "25 stages", kind: "twentyfive", need: 25, unit: "stages", what: "Pass 25 stages, in any course.", count: (s: Stats) => s.passed.length },
    { title: "3-day streak", kind: "three", need: 3, unit: "days", what: "Work on Crux three days in a row.", count: (s: Stats) => s.best_streak },
    { title: "7-day streak", kind: "seven", need: 7, unit: "days", what: "Work on Crux seven days in a row.", count: (s: Stats) => s.best_streak },
  ] as const;

  const when = (stamp: string) => { if (!stamp) return ""; const d = new Date(stamp); return `${d.getDate()} ${d.toLocaleString(undefined, { month: "short" })}`; };
  const latest = (slug: string) => when(stats.passed.filter((p) => p.course === slug).map((p) => p.passed_at).sort().pop() ?? "");

  const milestones = $derived(MILESTONES.map((m) => {
    const earned = !!stats.milestones.find((x) => x.title === m.title)?.earned;
    const value = Math.min(m.count(stats), m.need);
    return { ...m, earned, value };
  }));
  const medals = $derived(stats.courses.filter((c) => !enrolledOnly || courses.find((x) => x.slug === c.course)?.enrolled).map((c) => {
    const card = courses.find((x) => x.slug === c.course);
    const total = card?.stages_total ?? 0;
    const passed = card?.stages_passed ?? 0;
    return { slug: c.course, title: c.title, earned: c.earned, passed, total, progress: c.earned ? 1 : total ? passed / total : 0, date: c.earned ? latest(c.course) : "" };
  }));
  const earnedCount = $derived(milestones.filter((m) => m.earned).length + medals.filter((m) => m.earned).length);

  // the next badge: the first milestone not yet earned, else the course closest to finishing
  const next = $derived.by(() => {
    const m = milestones.find((x) => !x.earned);
    if (m) return { title: m.title, what: m.what, detail: `${m.value} of ${m.need} ${m.unit}`, progress: m.value / m.need, milestone: m, slug: "" };
    const c = medals.filter((x) => !x.earned).sort((a, b) => b.progress - a.progress)[0];
    if (c) return { title: c.title, what: "Finish every stage in this course.", detail: `${c.passed} of ${c.total} stages`, progress: c.progress, milestone: null, slug: c.slug };
    return null;
  });

  async function save(slug: string) {
    note = "";
    try {
      const b = await api(`/buildlog/${enc(slug)}`);
      const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([b.svg], { type: "image/svg+xml" })); a.download = `crux-${slug}.svg`; a.click(); URL.revokeObjectURL(a.href);
    } catch (e) { note = message(e); }
  }
</script>

<section class="block badges-block">
  <div class="block-head"><h2>Badges</h2><span class="dim">{earnedCount} earned</span></div>

  {#if next}
    <div class="next-badge">
      <div class="next-art">
        {#if next.milestone}<Emblem kind={next.milestone.kind} value={next.milestone.value} need={next.milestone.need} size={120} />{:else}<Medal slug={next.slug} progress={next.progress} width={240} />{/if}
      </div>
      <div class="next-text">
        <span class="next-label">Next to earn</span>
        <h3>{next.title}</h3>
        <p>{next.what}</p>
        <div class="bar" role="progressbar" aria-label={`${next.title}: ${next.detail}`} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(next.progress * 100)}><span style:width={`${Math.round(next.progress * 100)}%`}></span></div>
        <p class="dim">{next.detail}</p>
      </div>
    </div>
  {:else}
    <p class="dim">Every badge is earned.</p>
  {/if}

  {#if medals.length}
    <h3 class="badge-sub">Courses</h3>
    <div class="medal-grid">
      {#each medals as m (m.slug)}
        <div class="medal-card" class:is-locked={!m.earned}>
          <Medal slug={m.slug} progress={m.progress} earned={m.earned} />
          <span class="mc-title">{m.title}</span>
          <span class="bar" class:is-done={m.earned} aria-hidden="true"><span style:width={`${Math.round(m.progress * 100)}%`}></span></span>
          {#if m.earned}
            <span class="mc-sub">Finished {m.date}</span>
            <button type="button" class="btn-outline mc-action" onclick={() => save(m.slug)}>Save badge</button>
          {:else}
            <span class="mc-sub">{m.passed} of {m.total} stages</span>
            <a class="mc-action link dim" href={"#/c/" + m.slug}>Open course</a>
          {/if}
        </div>
      {/each}
    </div>
  {/if}

  <h3 class="badge-sub">Milestones</h3>
  <ul class="emblem-grid">
    {#each milestones as m (m.title)}
      <li>
        <div class="emblem-card" class:is-locked={!m.earned} role="group" tabindex="0" aria-label={`${m.title}. ${m.earned ? "Earned." : `${m.what} ${m.value} of ${m.need} ${m.unit}.`}`}>
          <Emblem kind={m.kind} value={m.value} need={m.need} earned={m.earned} />
          <span class="mc-title">{m.title}</span>
          <span class="mc-sub">{m.earned ? "Earned" : `${m.what} ${m.value} of ${m.need} ${m.unit}.`}</span>
        </div>
      </li>
    {/each}
  </ul>
  {#if note}<p class="small bad" role="alert">{note}</p>{/if}
</section>
