import Hls from 'hls.js';
import { get } from 'svelte/store';
import { player, notify } from './stores.js';
import { mediaUrl } from './api.js';

const audio = new Audio();
audio.preload = 'metadata';

let hls = null;
let lastSave = 0;
let pendingSeek = null;

const posKey = (id) => `hs_pos_${id}`;

export function savedPosition(id) {
  return Number(localStorage.getItem(posKey(id)) || 0);
}

function savePosition(track, seconds) {
  if (track) localStorage.setItem(posKey(track.id), String(Math.floor(seconds)));
}

function curTrack() {
  const p = get(player);
  return p.queue[p.order[p.pos]] || null;
}

function cleanupSource() {
  if (hls) {
    hls.destroy();
    hls = null;
  }
  audio.pause();
  audio.removeAttribute('src');
  audio.load();
}

/** Wire audio element events into the store. Call once at startup. */
export function initPlayer() {
  audio.volume = get(player).volume;

  audio.addEventListener('loadedmetadata', () => {
    player.update((p) => ({ ...p, duration: audio.duration || 0 }));
    const t = curTrack();
    if (pendingSeek != null) {
      audio.currentTime = pendingSeek;
      pendingSeek = null;
    } else if (t) {
      // resume playback where the user left off
      const saved = savedPosition(t.id);
      if (saved > 10 && audio.duration && saved < audio.duration - 10) {
        audio.currentTime = saved;
      }
    }
  });

  audio.addEventListener('timeupdate', () => {
    player.update((p) => ({ ...p, time: audio.currentTime }));
    const now = Date.now();
    if (now - lastSave > 5000) {
      lastSave = now;
      savePosition(curTrack(), audio.currentTime);
    }
  });

  audio.addEventListener('ended', () => {
    const t = curTrack();
    if (t) localStorage.removeItem(posKey(t.id));
    next(true);
  });

  audio.addEventListener('play', () => player.update((p) => ({ ...p, playing: true })));
  audio.addEventListener('pause', () => player.update((p) => ({ ...p, playing: false })));
  audio.addEventListener('waiting', () => player.update((p) => ({ ...p, buffering: true })));
  audio.addEventListener('playing', () => player.update((p) => ({ ...p, buffering: false })));

  audio.addEventListener('error', () => {
    if (!audio.currentSrc && !hls) return; // no source loaded, not an error
    player.update((p) => ({ ...p, buffering: false, playing: false }));
    const t = curTrack();
    if (t) notify(`Не удалось воспроизвести «${t.title}», пропускаю…`);
    next(true);
  });
}

function loadCurrent(autoplay = true, seekTo = null) {
  const p = get(player);
  const t = curTrack();
  if (!t) return;
  pendingSeek = seekTo;
  cleanupSource();

  const mode = p.mode;
  if (mode === 'lossless') {
    audio.src = mediaUrl(t.stream_url);
  } else if (Hls.isSupported()) {
    hls = new Hls({ maxBufferLength: 30 });
    const src = mode === 'auto' ? t.hls_url : `/api/stream/${t.id}/hls/${mode}k/index.m3u8`;
    hls.loadSource(mediaUrl(src));
    hls.attachMedia(audio);
    if (mode !== 'auto') {
      hls.on(Hls.Events.MANIFEST_PARSED, () => {
        const idx = hls.levels.findIndex((l) => Math.round(l.bitrate / 1000) === Number(mode));
        if (idx >= 0) hls.currentLevel = idx;
      });
    }
    hls.on(Hls.Events.ERROR, (_e, data) => {
      if (data.fatal) notify('Ошибка HLS-потока');
    });
  } else if (audio.canPlayType('application/vnd.apple.mpegurl')) {
    // Safari native HLS
    audio.src = mediaUrl(t.hls_url);
  } else {
    notify('Браузер не поддерживает ни один способ воспроизведения');
    return;
  }

  audio.load();
  if (autoplay) audio.play().catch(() => {});
}

/** Start playing `tracks` from `index`; the list becomes the queue. */
export function playQueue(tracks, index = 0) {
  if (!tracks || !tracks.length) return;
  const p = get(player);
  player.set({
    ...p,
    queue: tracks,
    order: tracks.map((_, i) => i),
    pos: index,
    time: 0,
    duration: 0,
  });
  loadCurrent(true);
}

export function togglePlay() {
  const p = get(player);
  if (!p.queue.length) return;
  if (audio.paused) {
    if (!audio.currentSrc && !hls) loadCurrent(true);
    else audio.play().catch(() => {});
  } else {
    audio.pause();
  }
}

export function next(auto = false) {
  const p = get(player);
  if (!p.queue.length) return;
  if (auto && p.repeat === 'one') {
    audio.currentTime = 0;
    audio.play().catch(() => {});
    return;
  }
  if (p.pos + 1 < p.order.length) {
    player.set({ ...p, pos: p.pos + 1 });
    loadCurrent(true);
  } else if (p.repeat === 'all') {
    player.set({ ...p, pos: 0 });
    loadCurrent(true);
  } else {
    player.update((p) => ({ ...p, playing: false }));
  }
}

export function prev() {
  const p = get(player);
  if (!p.queue.length) return;
  if (audio.currentTime > 5) {
    audio.currentTime = 0;
    return;
  }
  if (p.pos > 0) {
    player.set({ ...p, pos: p.pos - 1 });
    loadCurrent(true);
  } else {
    audio.currentTime = 0;
  }
}

/** Jump to a position inside the current playback order. */
export function jumpTo(orderPos) {
  const p = get(player);
  if (orderPos < 0 || orderPos >= p.order.length || orderPos === p.pos) return;
  player.set({ ...p, pos: orderPos });
  loadCurrent(true);
}

export function setMode(mode) {
  const p = get(player);
  if (p.mode === mode) return;
  const at = audio.currentTime || 0;
  const hadSource = !!audio.currentSrc || !!hls;
  player.set({ ...p, mode });
  if (hadSource && curTrack()) loadCurrent(p.playing, at);
}

export function toggleShuffle() {
  const p = get(player);
  const n = p.queue.length;
  if (!n) return;
  if (!p.shuffle) {
    const cur = p.order[p.pos];
    const rest = p.order.filter((_, i) => i !== p.pos);
    for (let i = rest.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1));
      [rest[i], rest[j]] = [rest[j], rest[i]];
    }
    player.set({ ...p, shuffle: true, order: [cur, ...rest], pos: 0 });
  } else {
    const t = curTrack();
    const order = p.queue.map((_, i) => i);
    player.set({
      ...p,
      shuffle: false,
      order,
      pos: t ? order.indexOf(p.queue.findIndex((x) => x.id === t.id)) : 0,
    });
  }
}

export function cycleRepeat() {
  const p = get(player);
  const nextRepeat = p.repeat === 'off' ? 'all' : p.repeat === 'all' ? 'one' : 'off';
  player.set({ ...p, repeat: nextRepeat });
}

export function seek(t) {
  audio.currentTime = t;
  player.update((p) => ({ ...p, time: t }));
}

export function setVolume(v) {
  audio.volume = v;
  player.update((p) => ({ ...p, volume: v }));
}