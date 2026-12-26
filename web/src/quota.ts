// Account and daily limit (online only)
import {$, message, toast} from './lib/dom';
import {num} from './lib/format';
import {api, resumeCalls} from './lib/api';
import {t} from './lib/lang';
import {S, app, atLimit} from './lib/state';
export function readQuota(h: Headers) { // every answer carries the updated count
  const used = h.get('X-Quota-Used'), limit = h.get('X-Quota-Limit'); if (used == null || limit == null) return;
  S.me.quota = {used: +used, limit: +limit}; drawQuota();
}
export function drawQuota() {
  if (!S.me.quota) return;
  const el = $('quota'), {used, limit} = S.me.quota, old = el.dataset.state || '';
  let warned: string | null = null; try { warned = sessionStorage.getItem('quota-80') } catch {}
  const state = atLimit() ? 'over' : used >= limit * 0.8 && (old === 'near' || !warned) ? 'near' : '';
  if (state === old) return;
  el.dataset.state = state;
  el.innerHTML = state === 'over' ? `<span>${S.me.role === 'admin' ? t('<b>Hai finito le richieste di oggi ({0}).</b> Puoi azzerare il tuo conteggio dalla pagina <a href="#admin">Admin</a>.', num(limit, 0))
    : t('<b>Hai finito le richieste di oggi ({0}).</b> Chiedi all\'amministratore di sbloccarti: fino ad allora i dati non si aggiornano.', num(limit, 0))}</span><button>${t('Riprova')}</button>`
    : state ? `<span>${t('Hai usato {0} richieste su {1} oggi.', num(used, 0), num(limit, 0))}</span><button>${t('Ho capito')}</button>` : '';
  const b = el.querySelector('button');
  if (b && state === 'over') b.onclick = async () => {
    b.disabled = true;
    try { await api('/api/me'); if (atLimit()) toast(t('Il limite è ancora raggiunto')) } catch (e) { toast(t('Errore: {0}', message(e))) } finally { b.disabled = false }
  };
  if (b && state === 'near') { try { sessionStorage.setItem('quota-80', '1') } catch {} b.onclick = () => { el.dataset.state = el.innerHTML = '' } }
  if (old === 'over') { // unlocked: go on from where it stopped
    resumeCalls();
    if (!S.started) return location.reload();
    Object.keys(S.loaded).forEach(k => S.loaded[k] = false); app.resume();
  }
}
