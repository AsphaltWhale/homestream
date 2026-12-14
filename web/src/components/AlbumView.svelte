<script>
  import { api, mediaUrl } from '../lib/api.js';
  import { playQueue } from '../lib/player.js';
  import { navigate } from '../lib/router.js';
  import TrackList from './TrackList.svelte';

  let { id } = $props();

  let album = $state(null);
  let loading = $state(true);
  let err = $state('');
  let failedCover = $state(false);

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
      </div>
    </div>
  </div>
  <div class="detail-actions">
    <button
      class="btn primary"
      disabled={!album.tracks.length}
      onclick={() => playQueue(album.tracks, 0)}>▶ Играть альбом</button>
    <button class="btn" onclick={() => navigate('/albums')}>← Ко всем альбомам</button>
  </div>
  <TrackList tracks={album.tracks} />
{/if}