<script>
  import { setToken } from '../lib/api.js';

  let { onLogin } = $props();

  let username = $state('');
  let password = $state('');
  let err = $state('');
  let busy = $state(false);

  async function submit(e) {
    e.preventDefault();
    if (!username || !password || busy) return;
    busy = true;
    err = '';
    try {
      const res = await fetch('/api/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username, password }),
      });
      if (!res.ok) {
        const j = await res.json().catch(() => ({}));
        throw new Error(j.detail || 'Не удалось войти');
      }
      const body = await res.json();
      setToken(body.access_token, body.expires_in);
      onLogin(body.user);
    } catch (e2) {
      err = e2.message;
    } finally {
      busy = false;
    }
  }
</script>

<div class="login-wrap">
  <form class="login-card" onsubmit={submit}>
    <div class="logo">🎧</div>
    <h1>Homestream</h1>
    <input placeholder="Имя пользователя" bind:value={username} autocomplete="username" />
    <input type="password" placeholder="Пароль" bind:value={password} autocomplete="current-password" />
    {#if err}
      <div class="error-text">{err}</div>
    {/if}
    <button class="btn primary" type="submit" disabled={busy}>
      {busy ? 'Входим…' : 'Войти'}
    </button>
  </form>
</div>