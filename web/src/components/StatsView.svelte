<script>
  import { api } from '../lib/api.js';
  import { playQueue } from '../lib/player.js';
  import { fmtTime } from '../lib/format.js';
  import TrackList from './TrackList.svelte';

  const PERIODS = [
    { days: null, label: 'Всё время' },
    { days: 365, label: 'Год' },
    { days: 30, label: '30 дней' },
    { days: 7, label: 'Неделя' },
  ];
  const TOP_KINDS = [
    { kind: 'tracks', label: 'Треки' },
    { kind: 'artists', label: 'Исполнители' },
    { kind: 'albums', label: 'Альбомы' },
  ];

  let days = $state(null);
  let topKind = $state('tracks');
  let summary = $state(null);
  let top = $state([]);
  let history = $state([]);
  let histTotal = $state(0);
  let loading = $state(true);
  let err = $state('');

  function qs(extra = {}) {
    const q = new URLSearchParams();
    if (days !== null) q.set('days', String(days));
    for (const [k, v] of Object.entries(extra)) q.set(k, String(v));
    const s = q.toString();
    return s ? '?' + s : '';
  }

  async function load() {
    loading = true;
    err = '';
    try {
      const [sum, tp, hist] = await Promise.all([
        api('/api/stats/summary' + qs()),
        api('/api/stats/top' + qs({ kind: topKind, limit: 10 })),
        api('/api/history' + qs({ limit: 30 })),
      ]);
      summary = sum;
      top = tp.items;
      history = hist.items;
      histTotal = hist.total;
    } catch (e) {
      err = e.message;
    } finally {
      loading = false;
    }
  }

  $effect(() => {
    days;
    topKind;
    load();
  });

  function fmtLong(sec) {
    sec = Math.round(sec || 0);
    const h = Math.floor(sec / 3600);
    const m = Math.floor((sec % 3600) / 60);
    if (h) return `${h} ч ${m} мин`;
    if (m) return `${m} мин`;
    return `${sec} с`;
  }

  function fmtWhen(iso) {
    const d = new Date(iso);
    const now = new Date();
    const sameDay = d.toDateString() === now.toDateString();
    const yest = new Date(now);
    yest.setDate(now.getDate() - 1);
    const isYest = d.toDateString() === yest.toDateString();
    const time = d.toLocaleTimeString('ru-RU', { hour: '2-digit', minute: '2-digit' });
    if (sameDay) return `сегодня, ${time}`;
    if (isYest) return `вчера, ${time}`;
    return d.toLocaleDateString('ru-RU', { day: 'numeric', month: 'short' }) + ', ' + time;
  }

  const CLIENT_LABELS = { android: '📱 Android', desktop: '🖥 Desktop', web: '🌐 Web', other: '—' };

  // показать не больше 30 последних дней на графике
  let chartDays = $derived((summary?.daily || []).slice(-30));
  let chartMax = $derived(Math.max(1, ...chartDays.map((d) => d.plays)));
</script>

<h1 class="page-title">Статистика</h1>
<p class="page-sub">Ваша история прослушивания</p>

<div class="toolbar">
  {#each PERIODS as p}
    <button class="btn" class:primary={days === p.days} onclick={() => (days = p.days)}>
      {p.label}
    </button>
  {/each}
</div>

{#if loading}
  <div class="spinner"></div>
{:else if err}
  <p class="error-text">{err}</p>
{:else}
  <div class="stat-cards">
    <div class="stat-card">
      <div class="sc-value">{summary.plays}</div>
      <div class="sc-label">прослушиваний</div>
    </div>
    <div class="stat-card">
      <div class="sc-value">{fmtLong(summary.listening_s)}</div>
      <div class="sc-label">время прослушивания</div>
    </div>
    <div class="stat-card">
      <div class="sc-value">{summary.unique_tracks}</div>
      <div class="sc-label">уникальных треков</div>
    </div>
    <div class="stat-card">
      <div class="sc-value">{summary.unique_artists}</div>
      <div class="sc-label">уникальных исполнителей</div>
    </div>
  </div>

  {#if chartDays.length}
    <div class="chart card-panel">
      <div class="chart-title">Активность по дням</div>
      <div class="chart-bars">
        {#each chartDays as d}
          <div
            class="chart-bar"
            style="height:{Math.max(3, Math.round((d.plays / chartMax) * 100))}%"
            title="{d.date}: {d.plays} прослушиваний, {fmtLong(d.seconds)}"
          ></div>
        {/each}
      </div>
      <div class="chart-axis muted">
        <span>{chartDays[0].date}</span>
        <span>{chartDays[chartDays.length - 1].date}</span>
      </div>
    </div>
  {/if}

  <div class="toolbar" style="margin-top:22px">
    {#each TOP_KINDS as k}
      <button class="btn" class:primary={topKind === k.kind} onclick={() => (topKind = k.kind)}>
        Топ {k.label.toLowerCase()}
      </button>
    {/each}
  </div>

  {#if !top.length}
    <p class="muted">Пока нет прослушиваний за этот период.</p>
  {:else if topKind === 'tracks'}
    <div class="toolbar">
      <button class="btn primary" onclick={() => playQueue(top, 0)}>▶ Играть топ</button>
    </div>
    <TrackList tracks={top} />
  {:else if topKind === 'artists'}
    <div class="top-list">
      {#each top as a, i}
        <a class="top-row" href="#/artist/{a.id}">
          <span class="tr-num">{i + 1}</span>
          <span class="tr-name">{a.name}</span>
          <span class="tr-meta muted">{a.plays} прослуш. · {fmtLong(a.seconds)}</span>
        </a>
      {/each}
    </div>
  {:else}
    <div class="top-list">
      {#each top as a, i}
        <a class="top-row" href="#/album/{a.id}">
          <span class="tr-num">{i + 1}</span>
          <span class="tr-name">{a.title}</span>
          <span class="tr-meta muted">
            {a.artist ? a.artist + ' · ' : ''}{a.plays} прослуш. · {fmtLong(a.seconds)}
          </span>
        </a>
      {/each}
    </div>
  {/if}

  <h2 class="section-title">Недавно прослушанное</h2>
  {#if !history.length}
    <p class="muted">История пуста — включите любой трек.</p>
  {:else}
    <div class="toolbar">
      <button class="btn primary" onclick={() => playQueue(history, 0)}>▶ Играть историю</button>
      <span class="muted">всего: {histTotal}</span>
    </div>
    <div class="history-list">
      {#each history as t, i}
        <div class="history-row">
          <button class="icon-btn" title="Играть" onclick={() => playQueue(history, i)}>▶</button>
          <div class="hist-track">
            <div class="t-title">{t.title}</div>
            <div class="t-sub">{[t.artist, t.album].filter(Boolean).join(' · ') || '—'}</div>
          </div>
          <span class="tr-meta muted hist-when">{fmtWhen(t.played_at)}</span>
          <span class="badge" title="Источник стрима">{t.source === 'hls' ? 'HLS' : 'orig'}</span>
          <span class="badge" title="Клиент">{CLIENT_LABELS[t.client] || t.client}</span>
        </div>
      {/each}
    </div>
  {/if}
{/if}