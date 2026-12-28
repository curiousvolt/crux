// Types for the shared dot-picture motion module (web/packages/design/src/animate.js, which has no .d.ts).
declare module "@crux/design/animate.js" {
  export function animate(host: HTMLElement, slug: string): () => void;
}
