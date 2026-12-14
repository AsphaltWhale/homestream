import { mount } from 'svelte';
import App from './App.svelte';
import './styles.css';

// Svelte 5: mount(component, { target }) — the old positional form yields
// options.target === undefined and crashes with "appendChild of undefined".
mount(App, { target: document.getElementById('app') });