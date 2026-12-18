<script>
  import { api, mediaUrl } from '../lib/api.js';
  import { playQueue } from '../lib/player.js';
  import { startRadio } from '../lib/smart.js';
  import { navigate } from '../lib/router.js';
  import TrackList from './TrackList.svelte';

  let { id } = $props();

  let artist = $state(null);
  let albums = $state([]);
  let tracks = $state([]);
  let loading = $state(true);
  let err = $state('');
  let failedCovers = $state(new Set());

  function coverFail(id) {
    failedCovers = new Set([...failedCovers, id]);
  }

  async function load() {
    loading = true;
    err = '';
    artist = null;
    try {
      const [al, tr] = await Promise.all([
        api(`/api/library/artists/${id}/albums`),
        api(`/api/library/tracks?artist_id=${id}&limit=500&sort=album`),
      ]);
      artist = al.artist;
      albums = al.items;
      tracks = tr.items;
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
{:else if artist}
  <div class="detail-head">
    <div class="art" style="border-radius:50%">{artist.name.charAt(0).toUpperCase()}</div>
    <div>
      <h1>{artist.name}</h1>
      <div class="meta">{albums.length} альбом(ов) · {tracks.length} трек(ов)</div>
    </div>
  </div>
  <div class="detail-actions">
    <button
      class="btn primary"
      disabled={!tracks.length}
      onclick={() => playQueue(tracks, 0)}>▶ Играть все треки</button>
    <button
      class="btn"
      disabled={!tracks.length}
      onclick={() => startRadio({ artist_id: id })}>📻 Радио</button>
    <button class="btn" onclick={() => navigate('/artists')}>← Ко всем исполнителям</button>
  </div>

  {#if albums.length}
    <h2 style="font-size:17px;margin:6px 0 12px">Альбомы</h2>
    <div class="card-grid" style="margin-bottom:28px">
      {#each albums as al (al.id)}
        <div class="card" onclick={() => navigate('/album/' + al.id)}>
          {#if al.cover_url && !failedCovers.has(al.id)}
            <img
              class="art"
              src={mediaUrl(al.cover_url)}
              alt=""
              loading="lazy"
              onerror={() => coverFail(al.id)}
            />
          {:else}
            <div class="art">💿</div>
          {/if}
          <div class="c-title">{al.title}</div>
          <div class="c-sub">{al.year || ''} · {al.track_count} трек(ов)</div>
        </div>
      {/each}
    </div>
  {/if}

  <h2 style="font-size:17px;margin:6px 0 12px">Все треки</h2>
  <TrackList tracks={tracks} />
{/if}