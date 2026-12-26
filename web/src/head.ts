import {t} from './lib/lang';
import {forgetAll, look} from './lib/prefs';
look();
document.addEventListener('click', e => { // button of the privacy page
  const b = (e.target as Element).closest<HTMLButtonElement>('[data-forget]'); if (b) { forgetAll(); b.textContent = t('Scelte cancellate'); b.disabled = true }
});
