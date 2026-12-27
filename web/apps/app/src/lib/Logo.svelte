<script lang="ts">
  // Logo A: an ink corner with the amber "you" dot. Colours come from the tokens through classes (app.css).
  let { size = 26, class: cls = "" }: { size?: number; class?: string } = $props();
</script>
<svg class={"logo " + cls} width={size} height={size} viewBox="0 0 96 96" aria-hidden="true" focusable="false">
  <path class="logo-corner" d="M0 28C0 12.5 12.5 0 28 0H92C94.2 0 96 1.8 96 4V28C96 30.2 94.2 32 92 32H40C35.6 32 32 35.6 32 40V92C32 94.2 30.2 96 28 96H4C1.8 96 0 94.2 0 92Z" />
  <circle class="logo-dot" cx="78" cy="78" r="18" />
</svg>
