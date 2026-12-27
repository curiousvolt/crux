<script lang="ts">
  // A course picture (the dot halftone from @crux/design). progress = passed / total, 0..1.
  // With from (the progress before a pass), the new slice fills in left to right over 900ms.
  import { textureSvg } from "@crux/design/texture.js";
  let { slug = "", progress, from, pitch, width = 480, height = 300, variant, label = "" }:
    { slug?: string; progress?: number; from?: number; pitch?: number; width?: number; height?: number; variant?: "404"; label?: string } = $props();
  let started = $state(false);
  const animate = $derived(from !== undefined && progress !== undefined && from < progress);
  const w = $derived(Math.round(width * 0.72));
  const h = $derived(Math.round(height * 0.72));
  const base = $derived(textureSvg({ slug, width: w, height: h, pitch, variant, progress: animate ? from : progress }));
  const top = $derived(textureSvg({ slug, width: w, height: h, pitch, variant, progress }));
  $effect(() => {
    if (!animate) return;
    started = false;
    const t = setTimeout(() => (started = true), 40);
    return () => clearTimeout(t);
  });
  const share = (p: number | undefined) => (p === undefined ? 100 : Math.max(0, Math.min(1, p)) * 100);
</script>
<div class="pic" role="img" aria-label={label || undefined} aria-hidden={label ? undefined : "true"}>
  <div class="pic-base">{@html base}</div>
  {#if animate}
    <div class="pic-top" style:clip-path={`inset(0 ${100 - share(started ? progress : from)}% 0 0)`}>{@html top}</div>
  {/if}
</div>
