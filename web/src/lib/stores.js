import { writable } from 'svelte/store';

export const user = writable(null);
export const search = writable('');
export const toast = writable('');

let toastTimer = 0;
export function notify(msg) {
  toast.set(msg);
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => toast.set(''), 3500);
}

/**
 * Global player state.
 *  queue   — list of tracks (the context that was started)
 *  order   — playback order: indices into queue (shuffled or sequential)
 *  pos     — current position inside order
 *  mode    — 'lossless' | 'auto' | '96' | '160' | '320'
 *  repeat  — 'off' | 'all' | 'one'
 */
export const player = writable({
  queue: [],
  order: [],
  pos: 0,
  playing: false,
  mode: 'auto',
  volume: 0.9,
  repeat: 'off',
  shuffle: false,
  time: 0,
  duration: 0,
  buffering: false,
});