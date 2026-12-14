<script>
  import { player } from '../lib/stores.js';
  import {
    togglePlay,
    next,
    prev,
    seek,
    setMode,
    setVolume,
    toggleShuffle,
    cycleRepeat,
    jumpTo,
  } from '../lib/player.js';
  import { fmtTime, fmtSize, trafficEstimate } from '../lib/format.js';
  import { mediaUrl } from '../lib/api.js';

  let cur = $derived.by(() => {
    const p = $player;
    return p.queue[p.order[p.pos]] || null;
  });

  let showQuality = $state(false);
  let showQueue = $state(false);
  let scrub = $state(null);
  let failedFor = $state(null);

  const QUALITIES = [
    { v: 'lossless', label: 'Lossless (оригинал)' },
    { v: 'auto', label: 'Auto (HLS)' },
    { v: '96', label: '96 кбит/с' },
    { v: '160', label: '160 кбит/с' },
    { v: '320', label: '320 кбит/с' },
  ];

  function modeLabel(v) {
    return QUALITIES.find((q) => q.v === v)?.label || v;
  }

  const dur = $derived($player.duration || cur?.duration_s || 0);
  const time = $derived(scrub != null ? scrub : $player.time);

  function onScrubInput(e) {
    scrub = Number(e.target.value);
  }

  function onScrubChange(e) {
    seek(Number(e.target.value));
    scrub = null;
  }

  function closeMenus() {
    showQuality = false;
    showQueue = false;
  }
</script>

{#if showQuality || showQueue}
  <!-- сценарий: клик вне меню закрывает его -->
  <div
    style="position:fixed;inset:0;z-index:55"
    onclick={closeMenus}
    onkeydown={(e) => e.key === 'Escape' && closeMenus()}
  ></div>
{/if}

<div class="player-bar">
  <div class="pb-track">
    {#if cur}
      {#if cur.has_cover && cur.cover_url && failedFor !== cur.id}
        <img
          src={mediaUrl(cur.cover_url)}
          alt=""
          onerror={() => (failedFor = cur.id)}
        />
      {:else}
        <span class="no-cover">♫</span>
      {/if}
      <div class="t">
        <div class="t-title">{cur.title}</div>
        <div class="t-artist">{cur.artist || 'Неизвестный исполнитель'}</div>
      </div>
    {:else}
      <div class="t">
        <div class="t-title muted">Ничего не играет</div>
        <div class="t-artist">Выберите трек</div>
      </div>
    {/if}
  </div>

  <div class="pb-center">
    <div class="pb-buttons">
      <button
        class="icon-btn btn-shuffle"
        class:active={$player.shuffle}
        title="Перемешать"
        onclick={toggleShuffle}>🔀</button>
      <button class="icon-btn btn-prev" title="Предыдущий (Ctrl+←)" onclick={prev}>⏮</button>
      <button
        class="play-btn"
        title={$player.playing ? 'Пауза (Space)' : 'Играть (Space)'}
        onclick={togglePlay}>{$player.buffering ? '…' : $player.playing ? '⏸' : '▶'}</button>
      <button class="icon-btn btn-next" title="Следующий (Ctrl+→)" onclick={() => next(false)}>⏭</button>
      <button
        class="icon-btn btn-repeat"
        class:active={$player.repeat !== 'off'}
        title="Повтор: {$player.repeat === 'off' ? 'выкл' : $player.repeat === 'all' ? 'все' : 'один'}"
        onclick={cycleRepeat}>{$player.repeat === 'one' ? '🔂' : '🔁'}</button>
    </div>
    <div class="pb-progress">
      <span class="time">{fmtTime(time)}</span>
      <input
        type="range"
        min="0"
        max={dur || 1}
        step="0.5"
        value={time}
        oninput={onScrubInput}
        onchange={onScrubChange}
      />
      <span class="time right">{fmtTime(dur)}</span>
    </div>
  </div>

  <div class="pb-right">
    <div class="menu-wrap">
      <button class="btn" onclick={() => { showQuality = !showQuality; showQueue = false; }}>
        ♪ {modeLabel($player.mode)}
      </button>
      {#if showQuality}
        <div class="menu">
          <div class="q-title">
            Качество{cur ? ` · ≈${fmtSize(trafficEstimate(cur, $player.mode))} на трек` : ''}
          </div>
          {#each QUALITIES as q (q.v)}
            <button
              class:selected={$player.mode === q.v}
              onclick={() => {
                setMode(q.v);
                showQuality = false;
              }}>
              <span>{q.label}</span>
              <span class="est">≈{fmtSize(trafficEstimate(cur, q.v))}</span>
            </button>
          {/each}
        </div>
      {/if}
    </div>

    <div class="menu-wrap">
      <button
        class="icon-btn"
        class:active={showQueue}
        title="Очередь"
        onclick={() => { showQueue = !showQueue; showQuality = false; }}>☰</button>
      {#if showQueue}
        <div class="menu">
          <div class="q-title">Очередь ({$player.order.length})</div>
          {#each $player.order as qi, oi}
            <button
              class:selected={oi === $player.pos}
              onclick={() => {
                jumpTo(oi);
                showQueue = false;
              }}>
              <span class="queue-item">
                <span class="qi-num">{oi + 1}</span>
                <span class="qi-t">
                  {$player.queue[qi].title}
                  {#if $player.queue[qi].artist}<span class="muted"> — {$player.queue[qi].artist}</span>{/if}
                </span>
              </span>
            </button>
          {/each}
        </div>
      {/if}
    </div>

    <input
      type="range"
      class="vol-slider"
      min="0"
      max="1"
      step="0.05"
      value={$player.volume}
      style="width:90px"
      title="Громкость"
      oninput={(e) => setVolume(Number(e.target.value))}
    />
  </div>
</div>