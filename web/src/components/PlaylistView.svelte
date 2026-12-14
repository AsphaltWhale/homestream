<script>
  import { api } from '../lib/api.js';
  import { notify } from '../lib/stores.js';
  import { navigate } from '../lib/router.js';
  import { playQueue } from '../lib/player.js';
  import TrackList from './TrackList.svelte';

  let { id } = $props();

  let pl = $state(null);
  let loading = $state(true);
  let err = $state('');

  async function load() {
    loading = true;
    err = '';
    pl = null;
    try {
      pl = await api(`/api/playlists/${id}`);
    } catch (e) {
      err = e.message;
    } finally {
      loading = false;
    }
  }

  async function removeTrack(t) {
    try {
      await api(`/api/playlists/${id}/items/${t.id}`, { method: 'DELETE' });
      notify(`Убрано из плейлиста: ${t.title}`);
      await load();
    } catch (e) {
      notify(e.message);
    }
  }

  async function deletePlaylist() {
    if (!pl) return;
    if (!confirm(`Удалить плейлист «${pl.name}»?`)) return;
    try {
      await api(`/api/playlists/${pl.id}`, { method: 'DELETE' });
      notify('Плейлист удалён');
      navigate('/playlists');
    } catch (e) {
      notify(e.message);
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
{:else if pl}
  <div class="detail-head">
    <div class="art">♪</div>
    <div>
      <h1>{pl.name}</h1>
      <div class="meta">Плейлист · {pl.items.length} трек(ов)</div>
    </div>
  </div>
  <div class="detail-actions">
    <button
      class="btn primary"
      disabled={!pl.items.length}
      onclick={() => playQueue(pl.items, 0)}>▶ Играть плейлист</button>
    <button class="btn" onclick={() => navigate('/playlists')}>← Ко всем плейлистам</button>
    <span class="spacer" style="flex:1"></span>
    <button class="btn danger" onclick={deletePlaylist}>Удалить плейлист</button>
  </div>
  {#if pl.items.length}
    <TrackList tracks={pl.items} onRemove={removeTrack} />
  {:else}
    <p class="muted">Плейлист пуст. Добавьте треки через «＋» в любом списке.</p>
  {/if}
{/if}