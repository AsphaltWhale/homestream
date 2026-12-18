<script>
  import { api, mediaUrl } from '../lib/api.js';
  import { playQueue } from '../lib/player.js';
  import { startRadio } from '../lib/smart.js';
  import { navigate } from '../lib/router.js';
  import { user, notify } from '../lib/stores.js';
  import TrackList from './TrackList.svelte';

  let { id } = $props();

  let album = $state(null);
  let loading = $state(true);
  let err = $state('');
  let failedCover = $state(false);

  // metadata enrichment (MusicBrainz / Deezer) — admin only
  let identifyOpen = $state(false);
  let identifying = $state(false);
  let candidates = $state([]);
  let identifyErr = $state('');
  let applyingId = $state('');
  let applyErr = $state('');

  async function load() {
    loading = true;
    err = '';
    failedCover = false;
    album = null;
    try {
      album = await api(`/api/library/albums/${id}`);
    } catch (e) {
      err = e.message;
    } finally {
      loading = false;
    }
  }

  $effect(() => {
    id;
    load();
  });

  async function openIdentify() {
    identifyOpen = true;
    identifyErr = '';
    applyErr = '';
    candidates = [];
    identifying = true;
    try {
      const body = await api(`/api/library/albums/${id}/identify`, { method: 'POST' });
      candidates = body.candidates || [];
    } catch (e) {
      identifyErr = e.message;
    } finally {
      identifying = false;
    }
  }

  function closeIdentify() {
    if (applyingId) return; // don't close mid-apply
    identifyOpen = false;
  }

  async function applyCandidate(c) {
    if (applyingId) return;
    applyingId = c.id;
    applyErr = '';
    try {
      const res = await api(`/api/library/albums/${id}/apply-metadata`, {
        method: 'POST',
        body: {
          provider: c.provider || 'musicbrainz',
          id: c.id,
          title: c.title,
          artist: c.artist,
        },
      });
      notify(`Метаданные применены: ${res.matched_tracks}/${res.total_tracks} трек(ов)`);
      identifyOpen = false;
      await load();
    } catch (e) {
      applyErr = e.message;
    } finally {
      applyingId = '';
    }
  }
</script>

{#if loading}
  <div class="spinner"></div>
{:else if err}
  <p class="error-text">{err}</p>
{:else if album}
  <div class="detail-head">
    {#if album.tracks.length && album.tracks[0].has_cover && !failedCover}
      <img
        class="art"
        src={mediaUrl(album.tracks.find((t) => t.has_cover)?.cover_url)}
        alt=""
        onerror={() => (failedCover = true)}
      />
    {:else}
      <div class="art">💿</div>
    {/if}
    <div>
      <h1>{album.title}</h1>
      <div class="meta">
        {album.artist || '—'}{album.year ? ` · ${album.year}` : ''} ·
        {album.tracks.length} трек(ов)
        {#if album.mb_release_group_id || album.metadata_provider}
          <span
            class="badge"
            title={album.metadata_provider === 'deezer'
              ? 'Названия взяты из Deezer'
              : 'Названия взяты из MusicBrainz'}
          >
            {album.metadata_provider === 'deezer' ? 'Deezer ✓' : 'MB ✓'}
          </span>
        {/if}
      </div>
    </div>
  </div>
  <div class="detail-actions">
    <button
      class="btn primary"
      disabled={!album.tracks.length}
      onclick={() => playQueue(album.tracks, 0)}>▶ Играть альбом</button>
    <button
      class="btn"
      disabled={!album.tracks.length}
      onclick={() => startRadio({ album_id: id })}>📻 Радио</button>
    {#if $user?.role === 'admin'}
      <button class="btn" onclick={openIdentify}>🏷 Обновить метаданные</button>
    {/if}
    <button class="btn" onclick={() => navigate('/albums')}>← Ко всем альбомам</button>
  </div>
  <TrackList tracks={album.tracks} />

  {#if identifyOpen}
    <div
      class="modal-overlay"
      onclick={(e) => { if (e.target === e.currentTarget) closeIdentify(); }}
      onkeydown={(e) => { if (e.key === 'Escape') closeIdentify(); }}
      role="dialog"
      aria-modal="true"
      aria-label="Поиск метаданных"
      tabindex="-1"
    >
      <div class="modal">
        <div class="modal-head">
          <h2>Поиск метаданных</h2>
          <button class="btn" onclick={closeIdentify} aria-label="Закрыть">✕</button>
        </div>
        {#if identifying}
          <div class="spinner"></div>
          <p class="muted">Ищем релизы…</p>
        {:else if identifyErr}
          <p class="error-text">{identifyErr}</p>
        {:else if !candidates.length}
          <p class="muted">
            Ничего не найдено. Проверьте, что у альбома заполнены исполнитель
            и название, или повторите поиск позже.
          </p>
        {:else}
          <p class="muted">
            Сейчас: {album.title} — {album.artist || '—'}{album.year ? ` (${album.year})` : ''}
          </p>
          <ul class="cand-list">
            {#each candidates as c (c.id)}
              <li class="cand">
                <button
                  class="cand-btn"
                  class:applying={applyingId === c.id}
                  disabled={!!applyingId && applyingId !== c.id}
                  onclick={() => applyCandidate(c)}
                >
                  <span class="cand-title">
                    {c.title}{c.year ? ` (${c.year})` : ''}
                  </span>
                  <span class="cand-artist">
                    {c.artist || '—'}{c.type ? ` · ${c.type}` : ''}
                  </span>
                  <span class="cand-score" title="Насколько кандидаты похожи на текущее название">
                    {Math.round((c.score || 0) * 100)}%
                  </span>
                </button>
                {#if applyingId === c.id}
                  <span class="muted cand-busy">применяем…</span>
                {/if}
              </li>
            {/each}
          </ul>
          {#if applyErr}
            <p class="error-text">{applyErr}</p>
          {/if}
        {/if}
        <p class="muted modal-hint">
          Применение переписывает названия альбомов и треков в базе данных;
          сами аудиофайлы не изменяются.
        </p>
      </div>
    </div>
  {/if}
{/if}