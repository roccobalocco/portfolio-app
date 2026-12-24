// The two texts the person has accepted, and how they last came in. Only in this browser: nobody else is told.
import versions from '../../versions.json';
export type Way = 'guest' | 'google';
interface Accepted { privacy?: string; terms?: string; at?: string; way?: Way | undefined }
const KEY = 'portafoglio.start.v1';
let now: Accepted = {};
try { now = JSON.parse(localStorage.getItem(KEY) || '{}') } catch {}
const save = () => { try { localStorage.setItem(KEY, JSON.stringify(now)) } catch {} };
export const way = () => now.way;
export const accepted = () => now.privacy === versions.privacy && now.terms === versions.terms; // a new version of a text asks again
export const old = () => !!now.at && !accepted();
export function accept(w: Way) { now = accepted() ? {...now, way: w} : {...versions, at: new Date().toISOString(), way: w}; save() }
export function refuse() { now = {}; save() }
export function forgetWay() { if (now.way) { delete now.way; save() } }
