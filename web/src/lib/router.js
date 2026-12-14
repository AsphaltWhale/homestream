import { writable } from 'svelte/store';

function parse() {
  const h = window.location.hash.slice(1) || '/tracks';
  const [path, qs] = h.split('?');
  const params = Object.fromEntries(new URLSearchParams(qs || ''));
  const parts = path.split('/').filter(Boolean);
  return { path, parts, params };
}

export const route = writable(parse());

window.addEventListener('hashchange', () => route.set(parse()));

export function navigate(to) {
  if (window.location.hash.slice(1) === to) {
    route.set(parse());
  } else {
    window.location.hash = '#' + to;
  }
}