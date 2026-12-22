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
<label class="switch enrol"><input type="checkbox" checked={enrolled} onchange={set} /><span>I'm working on this</span></label>
{#if err}<p class="bad small" role="alert">{err}</p>{/if}
