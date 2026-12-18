import { api } from './api.js';
import { playQueue } from './player.js';
import { notify } from './stores.js';

/**
 * Build a radio queue around a seed (artist, album or track) and play it.
 * The server orders the queue: seed → album → artist → genre → random.
 */
export async function startRadio(seed, limit = 100) {
  const params = new URLSearchParams({ limit: String(limit) });
  if (seed.artist_id != null) params.set('artist_id', seed.artist_id);
  if (seed.album_id != null) params.set('album_id', seed.album_id);
  if (seed.track_id != null) params.set('track_id', seed.track_id);
  try {
    const body = await api(`/api/smart/radio?${params.toString()}`);
    if (!body.items.length) {
      notify('Радио: нечего воспроизвести');
      return;
    }
    playQueue(body.items, 0);
    notify(`📻 Радио: ${body.items.length} трек(ов)`);
  } catch (e) {
    notify(e.message);
  }
}