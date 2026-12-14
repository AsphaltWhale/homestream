<script>
  import { route, navigate } from '../lib/router.js';
  import { user } from '../lib/stores.js';

  let { logout } = $props();

  const links = [
    { to: '/tracks', label: 'Треки', icon: '♫' },
    { to: '/albums', label: 'Альбомы', icon: '💿' },
    { to: '/artists', label: 'Исполнители', icon: '🎤' },
    { to: '/playlists', label: 'Плейлисты', icon: '☰' },
  ];

  const first = $derived($route.parts[0] || 'tracks');
  const active = $derived(
    '/' +
      (first === 'album'
        ? 'albums'
        : first === 'artist'
          ? 'artists'
          : first === 'playlist'
            ? 'playlists'
            : first),
  );
</script>

<aside class="sidebar">
  <div class="logo">🎧 Homestream</div>
  {#each links as l}
    <a class="nav-link" class:active={active === l.to} href={'#' + l.to}>
      <span>{l.icon}</span> {l.label}
    </a>
  {/each}
  <div class="sidebar-footer">
    <span class="who">{$user?.username || ''}</span>
    <button class="icon-btn" title="Выйти" onclick={logout}>⎋</button>
  </div>
</aside>