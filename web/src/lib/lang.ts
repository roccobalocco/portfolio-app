declare const __LANG__: string, __LOCALE__: string; // from build.mjs, which makes one site per language
export const LANG = __LANG__, LOCALE = __LOCALE__;
/** `text` is one single-quoted literal in Italian: build.mjs puts the translation in its place. */
export const t = (text: string, ...args: (string | number)[]) => text.replace(/\{(\d+)\}/g, (m, i) => String(args[i] ?? m));
