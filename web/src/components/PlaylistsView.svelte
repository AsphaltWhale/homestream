<script>
  import { api } from '../lib/api.js';
  import { notify } from '../lib/stores.js';
  import { navigate } from '../lib/router.js';

  let items = $state([]);
  let loading = $state(true);
  let err = $state('');
  let newName = $state('');

  async function load() {
    loading = true;
    err = '';
    try {
      items = (await api('/api/playlists')).items;
    } catch (e) {
      err = e.message;
    } finally {
      loading = false;
    }
  }

  async function create(e) {
    e.preventDefault();
    const name = newName.trim();
    if (!name) return;
    try {
      const pl = await api('/api/playlists', { method: 'POST', body: { name } });
      notify(`Создан плейлист «${pl.name}»`);
      newName = '';
      await load();
    } catch (e2) {
      notify(e2.message);
    }
  }

  async function remove(pl) {
    if (!confirm(`Удалить плейлист «${pl.name}» вместе со всеми треками?`)) return;
    try {
      await api(`/api/playlists/${pl.id}`, { method: 'DELETE' });
      notify('Плейлист удалён');
      await load();
    } catch (e) {
      notify(e.message);
    }
  }

  $effect(() => {
    load();
  });
</script>

<h1 class="page-title">Плейлисты</h1>
<p class="page-sub">Личные плейлисты вашего аккаунта</p>

<form class="inline-form" onsubmit={create}>
  <input placeholder="Название нового плейлиста…" bind:value={newName} />
  <button class="btn primary" type="submit">Создать</button>
</form>

<h2 style="font-size:17px;margin:6px 0 12px">Умные плейлисты</h2>
<p class="page-sub">Собираются автоматически из библиотеки и вашей истории прослушивания</p>
<div class="chip-grid" style="margin-bottom:26px">
  <button class="chip" onclick={() => navigate('/smart/recent')}>🕐 Недавно играли</button>
  <button class="chip" onclick={() => navigate('/smart/frequent')}>🔥 Часто играемое</button>
  <button class="chip" onclick={() => navigate('/smart/new')}>✨ Новинки</button>
  <button class="chip" onclick={() => navigate('/smart/random')}>🎲 Случайные</button>
  <button class="chip" onclick={() => navigate('/smart/genre')}>🎸 По жанру</button>
  <button class="chip" onclick={() => navigate('/smart/decade')}>📅 По десятилетию</button>
</div>

<h2 style="font-size:17px;margin:6px 0 12px">Мои плейлисты</h2>

{#if loading}
  <div class="spinner"></div>
{:else if err}
  <p class="error-text">{err}</p>
{:else if !items.length}
  <p class="muted">Плейлистов пока нет. Создайте первый или добавьте трек через «＋» в списке треков.</p>
{:else}
  <div>
    {#each items as pl (pl.id)}
      <div class="pl-row" onclick={() => navigate('/playlist/' + pl.id)}>
        <div class="pl-art">♪</div>
        <div>
          <div class="pl-name">{pl.name}</div>
          <div class="pl-count">{pl.track_count} трек(ов)</div>
        </div>
        <span class="spacer"></span>
        <button
          class="icon-btn danger"
          title="Удалить плейлист"
          onclick={(e) => {
            e.stopPropagation();
            remove(pl);
          }}>🗑</button>
      </div>
    {/each}
  </div>
{/if}