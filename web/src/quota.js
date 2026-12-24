// Account and daily limit (online only)
import {$, toast} from './lib/dom';
import {num} from './lib/format';
import {api, resumeCalls} from './lib/api';
import {S, app, atLimit} from './lib/state';
export function readQuota(h) { // every answer carries the updated count
  if (!h.has('X-Quota-Used') || !h.has('X-Quota-Limit')) return;
  S.me.quota = {used: +h.get('X-Quota-Used'), limit: +h.get('X-Quota-Limit')}; drawQuota();
}
export function drawQuota() {
  const el = $('quota'), {used, limit} = S.me.quota, old = el.dataset.state || '';
  let warned; try { warned = sessionStorage.getItem('quota-80') } catch {}
  const state = atLimit() ? 'over' : used >= limit * 0.8 && (old === 'near' || !warned) ? 'near' : '';
  if (state === old) return;
  el.dataset.state = state;
  el.innerHTML = state === 'over' ? `<span><b>Hai finito le richieste di oggi (${num(limit, 0)}).</b> ${S.me.role === 'admin' ? 'Puoi azzerare il tuo conteggio dalla pagina <a href="#admin">Admin</a>.' : 'Chiedi all\'amministratore di sbloccarti: fino ad allora i dati non si aggiornano.'}</span><button>Riprova</button>`
    : state ? `<span>Hai usato ${num(used, 0)} richieste su ${num(limit, 0)} oggi.</span><button>Ho capito</button>` : '';
  const b = el.querySelector('button');
  if (state === 'over') b.onclick = async () => {
    b.disabled = true;
    try { await api('/api/me'); if (atLimit()) toast('Il limite è ancora raggiunto') } catch (e) { toast('Errore: ' + e.message) } finally { b.disabled = false }
  };
  if (state === 'near') { try { sessionStorage.setItem('quota-80', 1) } catch {} b.onclick = () => { el.dataset.state = el.innerHTML = '' } }
  if (old === 'over') { // unlocked: go on from where it stopped
    resumeCalls();
    if (!S.started) return location.reload();
    Object.keys(S.loaded).forEach(k => S.loaded[k] = false); app.reload();
  }
}
