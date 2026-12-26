declare const __LANG__: string, __LOCALE__: string, __LABELS__: Record<string, string>; // from build.mjs, which makes one site per language
export const LANG = __LANG__, LOCALE = __LOCALE__;
/** `text` is one single-quoted literal in Italian: build.mjs puts the translation in its place. */
export const t = (text: string, ...args: (string | number)[]) => text.replace(/\{(\d+)\}/g, (m, i) => String(args[i] ?? m));
const LABELS = /* @__PURE__ */ new Map(/* @__PURE__ */ Object.entries(__LABELS__)); // pure: left out of head.js, which has no labels. app/words/labels.json: values stored in Italian. Empty in the Italian site
/** A stored value, to show: areas, regions, countries, sectors... Never for a name written by the user. */
export const label = (value: string) => LABELS.get(value) ?? value;
/** The value to store for the text of a field that showed `label(old)`. A name in `used` stays as it is: renamed, it would split from the rest. */
export const stored = (text: string, old: string, used: string[] = []) => text === label(old) ? old : used.includes(text.trim()) ? text.trim() : [...LABELS].find(([, x]) => x.toLowerCase() === text.trim().toLowerCase())?.[0] ?? text;
