export function fmtTime(s) {
  if (!s || !isFinite(s) || s < 0) return '0:00';
  s = Math.floor(s);
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = s % 60;
  if (h) return `${h}:${String(m).padStart(2, '0')}:${String(sec).padStart(2, '0')}`;
  return `${m}:${String(sec).padStart(2, '0')}`;
}

export function fmtSize(bytes) {
  if (!bytes || bytes <= 0) return '—';
  const mb = bytes / 1024 / 1024;
  if (mb >= 1024) return (mb / 1024).toFixed(2) + ' ГБ';
  return mb.toFixed(1) + ' МБ';
}

/**
 * Rough traffic estimate for playing one track.
 * mode: 'lossless' | 'auto' | '96' | '160' | '320' (kbps tiers)
 */
export function trafficEstimate(track, mode) {
  if (!track) return 0;
  const dur = track.duration_s || 0;
  if (mode === 'lossless') return track.file_size || 0;
  // 'auto' ≈ the middle tier of the ladder
  const kbps = mode === 'auto' ? 160 : Number(mode) || 0;
  return Math.round(((kbps * 1000) / 8) * dur);
}