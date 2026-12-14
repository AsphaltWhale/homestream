<script>
  import { api } from '../lib/api.js';
  import { search } from '../lib/stores.js';
  import { playQueue } from '../lib/player.js';
  import TrackList from './TrackList.svelte';

  let items = $state([]);
  let total = $state(0);
  let offset = $state(0);
  let sort = $state('added');
  let loading = $state(true);
  let err = $state('');
  const LIMIT = 200;

  async function fetchPage(from) {
    const q = new URLSearchParams({
      sort,
      limit: String(LIMIT),
      offset: String(from),
      search: $search,
    });
    return api('/api/library/tracks?' + q.toString());
  }

  async function load() {
    loading = true;
    err = '';
    try {
      const data = await fetchPage(0);
      items = data.items;
      total = data.total;
      offset = data.items.length;
    } catch (e) {
      err = e.message;
    } finally {
      loading = false;
    }
  }

  async function loadMore() {
    try {
      const data = await fetchPage(offset);
      items = [...items, ...data.items];
      offset += data.items.length;
    } catch (e) {
      err = e.message;
    }
  }

  $effect(() => {
    $search;
    sort;
    load();
  });
</script>

<h1 class="page-title">Треки</h1>
<p class="page-sub">
  {total} в библиотеке{#if $search} · поиск: «{$search}»{/if}
</p>

<div class="toolbar">
  <button
    class="btn primary"
    disabled={!items.length}
    onclick={() => playQueue(items, 0)}>▶ Играть всё</button>
  <span class="spacer"></span>
  <select bind:value={sort} title="Сортировка">
    <option value="added">Недавно добавленные</option>
    <option value="title">По названию</option>
    <option value="artist">По исполнителю</option>
    <option value="album">По альбому</option>
    <option value="duration">По длительности</option>
  </select>
</div>

{#if loading}
  <div class="spinner"></div>
{:else if err}
  <p class="error-text">{err}</p>
{:else if !items.length}
  <p class="muted">Ничего не найдено. Загрузите музыку и запустите сканирование на сервере.</p>
{:else}
  <TrackList tracks={items} />
  {#if offset < total}
    <p style="text-align:center;margin-top:16px">
      <button class="btn" onclick={loadMore}>Показать ещё ({total - offset})</button>
    </p>
  {/if}
{/if}