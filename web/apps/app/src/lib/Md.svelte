<script lang="ts">
  import { markdown } from "../md";
  let { text, class: cls = "" }: { text: string; class?: string } = $props();
</script>
<div class={"md " + cls}>{@html markdown(text)}</div>
