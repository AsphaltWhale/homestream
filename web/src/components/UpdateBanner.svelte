<script>
  import { onMount } from 'svelte';
  import { api } from '../lib/api.js';

  // M8 updater: the server checks GitHub releases (cached a day) and reports
  // here for admins. Dismissal is per-version and per-session — a new version
  // brings the banner back.
  const DISMISS_KEY = 'hs_update_dismissed_v1';
  let info = null;

  onMount(async () => {
    try {
      const res = await api('/api/admin/updates');
      if (res && res.available && sessionStorage.getItem(DISMISS_KEY) !== res.latest) {
        info = res;
      }
    } catch {
      /* offline, disabled (HS_UPDATE_CHECK=0) or not admin — stay quiet */
    }
  });

  function dismiss() {
    try { sessionStorage.setItem(DISMISS_KEY, info.latest); } catch { /* private mode */ }
    info = null;
  }
</script>

{#if info}
  <div class="update-banner">
    <span>
      🆕 Доступна новая версия: <b>{info.latest}</b>
      <span class="muted">(установлена {info.current})</span>
    </span>
    <a class="btn" href={info.url} target="_blank" rel="noopener">Подробнее</a>
    <button class="icon-btn" title="Скрыть" on:click={dismiss}>✕</button>
  </div>
{/if}
