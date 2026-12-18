<script>
  import { onMount } from 'svelte';
  import { route, navigate } from './lib/router.js';
  import { user, search, toast } from './lib/stores.js';
  import { api, getToken, clearToken, initAuth } from './lib/api.js';
  import { initPlayer } from './lib/player.js';
  import { initHotkeys, initMediaSession } from './lib/media.js';
  import Login from './components/Login.svelte';
  import Sidebar from './components/Sidebar.svelte';
  import PlayerBar from './components/PlayerBar.svelte';
  import TracksView from './components/TracksView.svelte';
  import AlbumsView from './components/AlbumsView.svelte';
  import AlbumView from './components/AlbumView.svelte';
  import ArtistsView from './components/ArtistsView.svelte';
  import ArtistView from './components/ArtistView.svelte';
  import StatsView from './components/StatsView.svelte';
  import PlaylistsView from './components/PlaylistsView.svelte';
  import PlaylistView from './components/PlaylistView.svelte';
  import SmartView from './components/SmartView.svelte';
  import UpdateBanner from './components/UpdateBanner.svelte';

  let searchInput = '';
  let debounceT = 0;

  onMount(() => {
    initPlayer();
    initHotkeys();
    initMediaSession();
    initAuth();
    if (getToken()) {
      api('/api/auth/me')
        .then((u) => user.set(u))
        .catch(() => user.set(null));
    }
  });

  function onLogin(u) {
    user.set(u);
    navigate('/tracks');
  }

  function logout() {
    clearToken();
    user.set(null);
    navigate('/login');
  }

  function onSearchInput() {
    clearTimeout(debounceT);
    debounceT = setTimeout(() => search.set(searchInput.trim()), 300);
  }

  $: section = $route.parts[0] || 'tracks';
  $: id = $route.parts[1] || '';
</script>

{#if !$user}
  <Login {onLogin} />
{:else}
  <div class="shell">
    <Sidebar {logout} />
    <div class="main">
      <div class="main-header">
        <input
          placeholder="Поиск по библиотеке…"
          value={searchInput}
          oninput={onSearchInput}
        />
        <span class="muted">треки · альбомы · исполнители</span>
      </div>
      {#if $user.role === 'admin'}
        <UpdateBanner />
      {/if}
      <div class="content">
        {#if section === 'tracks'}
          <TracksView />
        {:else if section === 'albums'}
          <AlbumsView />
        {:else if section === 'album'}
          <AlbumView {id} />
        {:else if section === 'artists'}
          <ArtistsView />
        {:else if section === 'artist'}
          <ArtistView {id} />
        {:else if section === 'playlists'}
          <PlaylistsView />
        {:else if section === 'playlist'}
          <PlaylistView {id} />
        {:else if section === 'smart'}
          <SmartView kind={id} />
        {:else if section === 'stats'}
          <StatsView />
        {:else}
          <TracksView />
        {/if}
      </div>
    </div>
    <PlayerBar />
  </div>
{/if}

{#if $toast}
  <div class="toast">{$toast}</div>
{/if}