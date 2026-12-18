<script>
  import { api } from '../lib/api.js';
  import { route, navigate } from '../lib/router.js';
  import { playQueue } from '../lib/player.js';
  import TrackList from './TrackList.svelte';

  let { kind } = $props();

  const TITLES = {
    recent: 'Недавно играли',
    frequent: 'Часто играемое',
    new: 'Новинки',
    random: 'Случайные треки',
    genre: 'По жанру',
    decade: 'По десятилетию',
  };
  const SUBS = {
    recent: 'Последнее из вашей истории прослушивания',
    frequent: 'Самое играемое за период',
    new: 'Недавно добавленные в библиотеку',
    random: 'Случайная выборка из библиотеки',
    genre: 'Все треки выбранного жанра',
    decade: 'Треки альбомов выбранного десятилетия',
  };

  let tracks = $state([]);
  let loading = $state(true);
  let err = $state('');
  let genres = $state([]);    // picker data for kind=genre
  let decades = $state([]);   // picker data for kind=decade

  let genre = $derived($route.params.genre || '');
  let decade = $derived($route.params.decade || '');

  async function loadPickers() {
    loading = true;
    err = '';
    try {
      if (kind === 'genre') genres = (await api('/api/smart/genres')).items;
      else if (kind === 'decade') decades = (await api('/api/smart/decades')).items;
    } catch (e) {
      err = e.message;
    } finally {
      loading = false;
    }
  }

  async function loadTracks() {
    loading = true;
    err = '';
    try {
      const q = new URLSearchParams({ kind, limit: '100' });
      if (genre) q.set('genre', genre);
      if (decade) q.set('decade', decade);
      tracks = (await api('/api/smart/tracks?' + q.toString())).items;
    } catch (e) {
      err = e.message;
    } finally {
      loading = false;
    }
  }

  function pickGenre(g) {
    navigate(`/smart/genre?genre=${encodeURIComponent(g)}`);
  }

  function pickDecade(d) {
    navigate(`/smart/decade?decade=${d}`);
  }

  function clearPick() {
    navigate(`/smart/${kind}`);
  }

  $effect(() => {
    kind;
    genre;
    decade;
    if ((kind === 'genre' && !genre) || (kind === 'decade' && !decade)) {
      loadPickers();
    } else {
      loadTracks();
    }
  });
</script>

<h1 class="page-title">
  {TITLES[kind] || 'Умный плейлист'}
  {#if genre}<span class="muted">: {genre}</span>{/if}
  {#if decade}<span class="muted">: {decade}-е</span>{/if}
</h1>
<p class="page-sub">{SUBS[kind] || ''}</p>

{#if (kind === 'genre' || kind === 'decade') && (genre || decade)}
  <div class="toolbar">
    <button class="btn primary" disabled={!tracks.length}
      onclick={() => playQueue(tracks, 0)}>▶ Играть всё</button>
    <span class="spacer"></span>
    <button class="btn" onclick={clearPick}>← Выбрать заново</button>
  </div>
{/if}

{#if loading}
  <div class="spinner"></div>
{:else if err}
  <p class="error-text">{err}</p>
{:else if kind === 'genre' && !genre}
  {#if !genres.length}
    <p class="muted">В библиотеке пока нет треков с жанрами. Жанры берутся из тегов файлов
      или подтягиваются при обогащении метаданных (Deezer).</p>
  {:else}
    <div class="chip-grid">
      {#each genres as g (g.genre)}
        <button class="chip" onclick={() => pickGenre(g.genre)}>
          {g.genre} <span class="muted">({g.count})</span>
        </button>
      {/each}
    </div>
  {/if}
{:else if kind === 'decade' && !decade}
  {#if !decades.length}
    <p class="muted">В библиотеке нет альбомов с известным годом.</p>
  {:else}
    <div class="chip-grid">
      {#each decades as d (d.decade)}
        <button class="chip" onclick={() => pickDecade(d.decade)}>
          {d.decade}-е <span class="muted">({d.count})</span>
        </button>
      {/each}
    </div>
  {/if}
{:else if kind === 'recent' || kind === 'frequent'}
  {#if !tracks.length}
    <p class="muted">Пока пусто — включите треки, и история появится здесь.</p>
  {:else}
    <div class="toolbar">
      <button class="btn primary" onclick={() => playQueue(tracks, 0)}>▶ Играть всё</button>
      <span class="spacer"></span>
    </div>
    <TrackList tracks={tracks} />
  {/if}
{:else}
  {#if !tracks.length}
    <p class="muted">Ничего не нашлось.</p>
  {:else}
    {#if !(kind === 'genre' || kind === 'decade')}
      <div class="toolbar">
        <button class="btn primary" onclick={() => playQueue(tracks, 0)}>▶ Играть всё</button>
        {#if kind === 'random'}
          <button class="btn" onclick={loadTracks}>🔀 Ещё порцию</button>
        {/if}
        <span class="spacer"></span>
      </div>
    {/if}
    <TrackList tracks={tracks} />
  {/if}
{/if}