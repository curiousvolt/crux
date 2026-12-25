<script lang="ts">
  // A milestone emblem: a tile with a grid of dots in the course-picture style. Lit dots show progress; earned ones are all lit.
  let { kind, value, need, earned = false, size = 104 }: { kind: "single" | "ten" | "twentyfive" | "three" | "seven"; value: number; need: number; earned?: boolean; size?: number } = $props();
  const row = (n: number) => Array.from({ length: n }, (_, i) => i);
  const PATTERNS: Record<string, [number, number, number][]> = {
    single: [[50, 50, 15]],
    ten: row(10).map((i) => [18 + (i % 5) * 16, 38 + Math.floor(i / 5) * 24, 6]),
    twentyfive: row(25).map((i) => [22 + (i % 5) * 14, 22 + Math.floor(i / 5) * 14, 5]),
    three: [[22, 74, 9], [50, 50, 9], [78, 26, 9]],
    seven: row(7).map((i) => [12 + i * 13.3, 50 - 16 * Math.sin((Math.PI * i) / 6), 5.5]),
  };
  const dots = $derived(PATTERNS[kind]);
  const lit = $derived(earned ? dots.length : Math.round((dots.length * Math.min(value, need)) / need));
</script>

<svg class="emblem" class:is-earned={earned} viewBox="0 0 100 100" width={size} height={size} aria-hidden="true" focusable="false">
  <rect class="tile" x="0" y="0" width="100" height="100" rx="12" />
  {#each dots as d, i}<circle class:on={i < lit} cx={d[0]} cy={d[1]} r={d[2]} />{/each}
</svg>
