// M3.1: keyboard shortcuts + Media Session API (media keys, lock screen /
// OS media overlay). Wired once at startup from App.svelte.
import { get } from 'svelte/store';
import { player } from './stores.js';
import { togglePlay, next, prev, seek, seekBy, setVolume, toggleMute } from './player.js';
import { mediaUrl } from './api.js';

const SEEK_STEP = 5; // seconds per ←/→
const VOL_STEP = 0.05; // 5% per ↑/↓

function isTypingTarget(el) {
  if (!el || !el.tagName) return false;
  const tag = el.tagName.toUpperCase();
  return tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || el.isContentEditable;
}

function bumpVolume(delta) {
  const v = get(player).volume;
  setVolume(Math.min(1, Math.max(0, Math.round((v + delta) * 100) / 100)));
}

/**
 * Space — play/pause, ←/→ — ±5s, Ctrl+←/→ — prev/next track,
 * ↑/↓ — volume, M — mute. Ignored while typing in a field.
 */
export function initHotkeys() {
  window.addEventListener('keydown', (e) => {
    if (e.defaultPrevented || isTypingTarget(e.target)) return;
    if (e.metaKey || e.altKey) return;
    switch (e.key) {
      case ' ':
        e.preventDefault();
        togglePlay();
        break;
      case 'ArrowRight':
        e.preventDefault();
        if (e.ctrlKey) next(false);
        else seekBy(SEEK_STEP);
        break;
      case 'ArrowLeft':
        e.preventDefault();
        if (e.ctrlKey) prev();
        else seekBy(-SEEK_STEP);
        break;
      case 'ArrowUp':
        e.preventDefault();
        bumpVolume(VOL_STEP);
        break;
      case 'ArrowDown':
        e.preventDefault();
        bumpVolume(-VOL_STEP);
        break;
      case 'm':
      case 'M':
      case 'ь':
      case 'Ь': // Russian layout: the M key
        toggleMute();
        break;
      default:
        break;
    }
  });

  // Desktop shell (Tauri): global hotkeys (media keys, Ctrl+Alt+P/←/→)
  // arrive as CustomEvents on window — see desktop/src-tauri/src/main.rs.
  // No-ops in a plain browser tab.
  window.addEventListener('hs-hk', (e) => {
    switch (e.detail) {
      case 'playpause': togglePlay(); break;
      case 'next': next(false); break;
      case 'prev': prev(); break;
    }
  });
}

/** Media Session: metadata, action handlers, lock-screen position state. */
export function initMediaSession() {
  if (!('mediaSession' in navigator) || typeof MediaMetadata === 'undefined') return;
  const ms = navigator.mediaSession;

  ms.setActionHandler('play', () => {
    if (!get(player).playing) togglePlay();
  });
  ms.setActionHandler('pause', () => {
    if (get(player).playing) togglePlay();
  });
  ms.setActionHandler('previoustrack', () => prev());
  ms.setActionHandler('nexttrack', () => next(false));
  ms.setActionHandler('seekto', (details) => {
    if (details && details.seekTime != null && !isNaN(details.seekTime)) seek(details.seekTime);
  });

  let lastMetaId = null;
  let lastPosUpdate = 0;

  player.subscribe((p) => {
    const t = p.queue[p.order[p.pos]] || null;

    if (t) {
      if (t.id !== lastMetaId) {
        lastMetaId = t.id;
        const artwork =
          t.has_cover && t.cover_url
            ? [
                {
                  src: new URL(mediaUrl(t.cover_url), window.location.origin).href,
                  sizes: '512x512',
                },
              ]
            : [];
        try {
          ms.metadata = new MediaMetadata({
            title: t.title || '—',
            artist: t.artist || 'Неизвестный исполнитель',
            album: t.album || '',
            artwork,
          });
        } catch { /* MediaMetadata unsupported artwork — не критично */ }
      }
      try {
        ms.playbackState = p.playing ? 'PLAYING' : 'PAUSED';
      } catch { /* noop */ }
      const now = Date.now();
      if (p.duration && now - lastPosUpdate > 1000) {
        lastPosUpdate = now;
        try {
          ms.setPositionState({
            duration: p.duration,
            playbackRate: 1,
            position: Math.min(p.time || 0, p.duration),
          });
        } catch { /* invalid position state — пропуск */ }
      }
    } else if (lastMetaId !== null) {
      lastMetaId = null;
      try {
        ms.metadata = null;
        ms.playbackState = 'NONE';
      } catch { /* noop */ }
    }
  });
}