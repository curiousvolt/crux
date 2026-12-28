<script lang="ts">
  import { onMount } from "svelte";
  import { api, message } from "../api";
  import type { CourseCard } from "../types";
  import Texture from "../lib/Texture.svelte";
  let courses = $state<CourseCard[] | null>(null);
  let err = $state("");
  let due = $state<{ course: string; stage: string; n: number; title: string; attempts: number }[]>([]);
  let slides = $state<{ course: CourseCard; id: string; n: number; title: string; summary: string }[]>([]);
  let at = $state(0);
  const cur = $derived(slides[at]);
  const newest = $derived((courses ?? []).slice().sort((a, b) => (a.added < b.added ? 1 : a.added > b.added ? -1 : 0)).slice(0, 3));

  async function loadDue() { try { due = (await api("/review")).due; } catch { due = []; } }
  async function load() {
    loadDue();
    try {
      const list = (await api("/courses")).courses as CourseCard[];
      courses = list;
      // the courses you are working on come first; nothing ticked: suggest the shortest course
      const mineOpen = list.filter((c) => c.enrolled && c.stages_passed < c.stages_total).sort((a, b) => b.stages_passed - a.stages_passed);
      const pick = list.some((c) => c.enrolled) ? mineOpen : [...list].sort((a, b) => a.stages_total - b.stages_total).slice(0, 1);
      const found = await Promise.all(pick.map(async (course) => {
        const detail = await api(`/courses/${course.slug}`);
        const cur = detail.stages.find((s: any) => s.status === "current");
        return cur ? { course, id: cur.id, n: cur.n, title: cur.title, summary: cur.summary } : null;
      }));
      slides = found.filter((x) => x !== null);
      at = Math.min(at, Math.max(0, slides.length - 1));
    } catch (e) { err = message(e); }
  }
  onMount(() => { load(); });
  const passedOf = (c: CourseCard) => (c.stages_total ? c.stages_passed / c.stages_total : 0);
</script>

{#if err}<p class="bad" role="alert">{err}</p>{/if}

{#if cur}
  <section class="hero" aria-label="Continue">
    <div class="hero-text">
      <p class="kicker">{cur.course.title}, stage {cur.n} of {cur.course.stages_total}</p>
      <h1 class="hero-title">{cur.title}</h1>
      {#if cur.summary}<p class="hero-lead">{cur.summary}</p>{/if}
      <div class="hero-cta">
        <a class="btn btn-primary" href={`#/c/${cur.course.slug}/s/${cur.id}`}>{cur.course.stages_passed ? "Continue" : "Start"} <span class="arrow" aria-hidden="true">→</span></a>
      </div>
      {#if slides.length > 1}
        <div class="hero-nav">
          <span>{at + 1} / {slides.length}</span>
          <button type="button" onclick={() => (at = Math.max(0, at - 1))} disabled={at === 0} aria-label="Previous course">←</button>
          <button type="button" onclick={() => (at = Math.min(slides.length - 1, at + 1))} disabled={at === slides.length - 1} aria-label="Next course">→</button>
        </div>
      {/if}
    </div>
    <div class="hero-pic"><Texture slug={cur.course.slug} progress={cur.course.enrolled ? passedOf(cur.course) : undefined} width={600} height={460} label={cur.course.title} animated={!!cur.course.enrolled} /></div>
  </section>
{/if}

{#if due.length}
  <section class="review" aria-label="Review queue">
    <div>
      <h2>Worth another look: {due[0].title}</h2>
      <p>It took you {due[0].attempts} tries a week ago. Explain it back to Cruxie (type <code>/review</code>) to lock it in.{due.length > 1 ? ` ${due.length - 1} more waiting.` : ""}</p>
    </div>
    <a class="btn" href={`#/c/${due[0].course}/s/${due[0].stage}`}>Explain it back</a>
  </section>
{/if}

{#if courses}
  {#if newest.length}
    <section class="section" aria-label="Newest courses">
      <h2 class="section-head">Newest courses</h2>
      <ul class="courses">
        {#each newest as c (c.slug)}
          <li>
            <a class="course-row" href={"#/c/" + c.slug}>
              <Texture slug={c.slug} progress={c.enrolled ? passedOf(c) : undefined} width={120} height={120} animated={!!c.enrolled} />
              <div><h3>{c.title}</h3><p>{c.summary}</p></div>
              <span class="meta lang-col">{c.language}</span>
              <span class="meta">{c.level}</span>
              <span class="meta">{c.enrolled ? `${c.stages_passed} / ${c.stages_total} stages` : `${c.stages_total} stages`}</span>
              <span class="go" aria-hidden="true"><svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M4 10h11M11 5l5 5-5 5"/></svg></span>
            </a>
          </li>
        {/each}
      </ul>
      <a class="see-all" href="#/courses">
        <span><span class="see-all__title">See every course</span><span class="see-all__sub">New ones are being added</span></span>
        <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 10h11M11 5l5 5-5 5"/></svg>
      </a>
    </section>
  {:else}
    <section class="section">
      <div class="hero">
        <div class="hero-text">
          <h1 class="hero-title">No courses yet.</h1>
          <p class="hero-lead">Courses appear here once they are added to this Crux folder.</p>
          <div class="hero-cta"><a class="btn btn-primary" href="#/guide">Read the guide</a></div>
        </div>
        <div class="hero-pic"><Texture slug="" progress={0} width={600} height={460} label="No courses yet" /></div>
      </div>
    </section>
  {/if}
{:else if !err}<p class="dim">Loading…</p>{/if}
