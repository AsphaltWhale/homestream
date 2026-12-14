<script>
  import { api } from '../lib/api.js';
  import { search } from '../lib/stores.js';
  import { navigate } from '../lib/router.js';

  let items = $state([]);
  let total = $state(0);
  let loading = $state(true);
  let err = $state('');

  async function load() {
    loading = true;
    err = '';
    try {
      const q = new URLSearchParams({ search: $search, limit: '300' });
      const data = await api('/api/library/artists?' + q.toString());
      items = data.items;
      total = data.total;
    } catch (e) {
      err = e.message;
    } finally {
      loading = false;
    }
  }

  $effect(() => {
    $search;
    load();
  });
</script>

<h1 class="page-title">Исполнители</h1>
<p class="page-sub">{total}{#if $search} · поиск: «{$search}»{/if}</p>

{#if loading}
  <div class="spinner"></div>
{:else if err}
  <p class="error-text">{err}</p>
{:else if !items.length}
  <p class="muted">Исполнителей пока нет.</p>
{:else}
  <div class="card-grid">
    {#each items as a (a.id)}
      <div class="card" onclick={() => navigate('/artist/' + a.id)}>
        <div class="art">{a.name.charAt(0).toUpperCase()}</div>
        <div class="c-title">{a.name}</div>
      </div>
    {/each}
  </div>
{/if}