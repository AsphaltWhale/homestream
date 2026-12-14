<script>
  import { api, mediaUrl } from '../lib/api.js';
  import { search } from '../lib/stores.js';
  import { navigate } from '../lib/router.js';

  let items = $state([]);
  let total = $state(0);
  let loading = $state(true);
  let err = $state('');
  let failedCovers = $state(new Set());

  function coverFail(id) {
    failedCovers = new Set([...failedCovers, id]);
  }

  async function load() {
    loading = true;
    err = '';
    try {
      const q = new URLSearchParams({ search: $search, limit: '300' });
      const data = await api('/api/library/albums?' + q.toString());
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

<h1 class="page-title">Альбомы</h1>
<p class="page-sub">{total}{#if $search} · поиск: «{$search}»{/if}</p>

{#if loading}
  <div class="spinner"></div>
{:else if err}
  <p class="error-text">{err}</p>
{:else if !items.length}
  <p class="muted">Альбомов пока нет.</p>
{:else}
  <div class="card-grid">
    {#each items as al (al.id)}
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
        <div class="c-sub">
          {[al.artist, al.year].filter(Boolean).join(', ')} · {al.track_count} трек(ов)
        </div>
      </div>
    {/each}
  </div>
{/if}