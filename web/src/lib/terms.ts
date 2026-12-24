// Glossary and chart helps: a chunk of their own, that arrives while the first data loads.
let words: typeof import('../glossary') | null = null;
/** Makes the technical words inside an element open their explanation. */
export const mark = (root: HTMLElement) => words?.mark(root);
export async function loadTerms() {
  try { const [w, help] = await Promise.all([import('../glossary'), import('../help')]); words = w; help.attach() }
  catch (e) { console.warn('glossary not loaded', e) } // the app works without it
}
