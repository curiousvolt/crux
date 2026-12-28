<script lang="ts">
  // A course poster: the course's full dot picture in a soft rectangle. Unearned, it is shown at about 45%, with the
  // passed share in full colour (the picture itself draws the unpassed part in grey).
  import Texture from "./Texture.svelte";
  let { slug, progress = 1, earned = false, width }: { slug: string; progress?: number; earned?: boolean; width?: number } = $props();
  // nothing passed yet: show the whole picture, faded, so the learner sees what they can win
  const empty = $derived(!earned && progress <= 0);
</script>

<span class="poster" class:is-earned={earned} class:is-empty={empty} style:width={width ? `${width}px` : undefined} aria-hidden="true">
  <span class="poster-art">
    <Texture {slug} progress={empty ? 1 : progress} width={480} height={300} animated={!empty} />
  </span>
</span>
