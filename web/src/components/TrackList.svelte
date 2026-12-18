<script>
  import { player, notify } from '../lib/stores.js';
  import { playQueue } from '../lib/player.js';
  import { startRadio } from '../lib/smart.js';
  import { fmtTime } from '../lib/format.js';
  import { api, mediaUrl } from '../lib/api.js';

  let { tracks, onRemove = null } = $props();

  let playlists = $state([]);
  let addFor = $state(null);
  let newName = $state('');
  let failedCovers = $state(new Set());

  let curId = $derived.by(() => {
    const p = $player;
    const t = p.queue[p.order[p.pos]];
    return t ? t.id : null;
  });

  function coverFail(id) {
    failedCovers = new Set([...failedCovers, id]);
  }

  async function openAdd(t, ev) {
    ev.stopPropagation();
    if (addFor === t.id) {
      addFor = null;
      return;
    }
    addFor = t.id;
    newName = '';
    try {
      playlists = (await api('/api/playlists')).items;
    } catch (e) {
      notify(e.message);
    }
  }

  async function addTo(pl, t) {
    try {
      await api(`/api/playlists/${pl.id}/items`, {
        method: 'POST',
        body: { track_id: t.id },
      });
      notify(`Добавлено в «${pl.name}»`);
    } catch (e) {
      notify(e.message);
    }
    addFor = null;
  }

  async function createAndAdd(t) {
    const name = newName.trim();
    if (!name) return;
    try {
      const pl = await api('/api/playlists', { method: 'POST', body: { name } });
      await api(`/api/playlists/${pl.id}/items`, {
        method: 'POST',
        body: { track_id: t.id },
      });
      notify(`Создан плейлист «${name}»`);
      addFor = null;
    } catch (e) {
      notify(e.message);
    }
  }
</script>

<div class="track-list">
  {#each tracks as t, i (t.id + ':' + i)}
    <div
      class="track-row"
      class:playing={curId === t.id}
      class:menu-open={addFor === t.id}
      onclick={() => playQueue(tracks, i)}
    >
      <span class="num">{i + 1}</span>
      {#if t.has_cover && t.cover_url && !failedCovers.has(t.id)}
        <img
          class="cover"
          src={mediaUrl(t.cover_url)}
          alt=""
          loading="lazy"
          onerror={() => coverFail(t.id)}
        />
      {:else}
        <span class="no-cover">♫</span>
      {/if}
      <div class="meta">
        <div class="t-title">{t.title}</div>
        <div class="t-sub">{[t.artist, t.album].filter(Boolean).join(' · ') || '—'}</div>
      </div>
      <span class="dur">{fmtTime(t.duration_s)}</span>
      <span class="actions">
        <button
          class="icon-btn"
          title="Радио от этого трека"
          onclick={(e) => {
            e.stopPropagation();
            startRadio({ track_id: t.id });
          }}>📻</button>
        <button class="icon-btn" title="Добавить в плейлист" onclick={(e) => openAdd(t, e)}>＋</button>
        {#if onRemove}
          <button
            class="icon-btn"
            title="Убрать из плейлиста"
            onclick={(e) => {
              e.stopPropagation();
              onRemove(t);
            }}>✕</button>
        {/if}
      </span>
      {#if addFor === t.id}
        <div class="add-menu" onclick={(e) => e.stopPropagation()}>
          {#if playlists.length}
            {#each playlists as pl (pl.id)}
              <button onclick={() => addTo(pl, t)}>
                {pl.name} <span class="muted">({pl.track_count})</span>
              </button>
            {/each}
            <div class="divider"></div>
          {/if}
          <input
            placeholder="Новый плейлист…"
            bind:value={newName}
            onkeydown={(e) => {
              if (e.key === 'Enter') createAndAdd(t);
            }}
          />
          <button onclick={() => createAndAdd(t)}>Создать и добавить</button>
        </div>
      {/if}
    </div>
  {/each}
</div>