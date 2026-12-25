<script lang="ts">
  import { api, message, enc } from "../api";
  let { slug, enrolled, onchange }: { slug: string; enrolled: boolean; onchange: (value: boolean) => void } = $props();
  let err = $state("");
  async function set(e: Event) {
    const box = e.target as HTMLInputElement;
    const value = box.checked;
    err = "";
    try { await api(`/courses/${enc(slug)}/enroll`, { enrolled: value }); onchange(value); }
    catch (x) { box.checked = !value; err = message(x); }
  }
</script>
<span class="enrol-wrap">
  <label class="switch"><input class="toggle" type="checkbox" checked={enrolled} onchange={set} /><span>I'm working on this</span></label>
  {#if err}<span class="small bad" role="alert">{err}</span>{/if}
</span>
