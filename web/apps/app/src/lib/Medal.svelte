<script lang="ts">
  // A course medallion: the course's own dot picture in a round disc, with a ring that shows progress.
  import Texture from "./Texture.svelte";
  let { slug, progress = 1, earned = false, size = 132 }: { slug: string; progress?: number; earned?: boolean; size?: number } = $props();
  const pct = $derived(Math.round(Math.max(0, Math.min(1, progress)) * 100));
  // nothing passed yet: show the whole course art, faded, so the learner sees what they can win
  const empty = $derived(!earned && progress <= 0);
</script>

<span class="medal" class:is-earned={earned} class:is-empty={empty} style:--size={`${size}px`} aria-hidden="true">
  <span class="medal-disc">
    <Texture {slug} progress={empty ? 1 : progress} width={Math.round(size / 0.72)} height={Math.round(size / 0.72)} />
  </span>
  <svg class="medal-ring" viewBox="0 0 100 100" focusable="false">
    <circle class="ring-track" cx="50" cy="50" r="47" />
    <circle class="ring-arc" cx="50" cy="50" r="47" pathLength="100" stroke-dasharray={`${pct} 100`} stroke-linecap={pct ? "round" : "butt"} />
  </svg>
</span>
