# Деплой Homestream: HTTPS и firewall

Руководство по безопасному доступу к серверу Homestream из локальной сети
и из интернета. Сервер по умолчанию слушает `0.0.0.0:8000` по HTTP.

## 1. Какой сценарий выбрать

| Сценарий | Решение |
|---|---|
| Только локальная сеть, есть домен | Вариант A: Caddy + Let's Encrypt (автоматически) |
| Только локальная сеть, только IP | Вариант B: Caddy с внутренней CA (`tls internal`) |
| Быстро и без прокси | Вариант C: HTTP в LAN + открыть порт в firewall |

Варианты A и B дают HTTPS на `https://имя-или-IP` и проксируют на
`127.0.0.1:8000`. Сам сервер при этом лучше оставить только на localhost.

## 2. Firewall

Нужно открыть **один** порт: 8000 (вариант C) или 443 (варианты A/B).
Порт 80 нужен только для получения сертификата Let's Encrypt (вариант A).

### Linux — ufw (Debian/Ubuntu)

```bash
sudo ufw allow 443/tcp        # HTTPS через прокси (A/B)
sudo ufw allow 80/tcp         # только для Let's Encrypt (A)
# sudo ufw allow 8000/tcp     # прямой HTTP (C) — несовместимо с A/B по безопасности
sudo ufw reload
```

### Linux — firewalld (Fedora/RHEL)

```bash
sudo firewall-cmd --permanent --add-port=443/tcp
sudo firewall-cmd --permanent --add-port=80/tcp    # только для варианта A
sudo firewall-cmd --reload
```

### Windows (хост Docker Desktop / нативный запуск)

```powershell
New-NetFirewallRule -DisplayName "Homestream HTTPS" -Direction Inbound `
  -Protocol TCP -LocalPort 443 -Action Allow
# вариант C: вместо 443 укажите 8000
```

или через netsh:

```bat
netsh advfirewall firewall add rule name="Homestream HTTPS" dir=in action=allow protocol=TCP localport=443
```

Проверка доступности из другой машины LAN:

```bash
curl -k https://<IP-сервера>/api/health     # для A/B (-k — пока сертификат не добавлен в доверенные)
curl http://<IP-сервера>:8000/api/health    # для C
```

## 3. Вариант A — домен + Let's Encrypt через Caddy

Caddy сам получает, продлевает и выпускает сертификат — вручную ничего
настраивать не нужно.

1. Направьте A-запись домена на IP сервера.
2. Установите Caddy (`apt install caddy` или бинарник с caddyserver.com).
3. `/etc/caddy/Caddyfile`:

```caddyfile
music.example.com {
    reverse_proxy 127.0.0.1:8000
}
```

4. ```bash
   sudo systemctl reload caddy
   ```

Продление автоматическое (таймер systemd у Caddy). Сервер при этом запускайте
с `HS_HOST=127.0.0.1` или published-портом только на localhost
(`ports: ["127.0.0.1:8000:8000"]` в docker-compose).

## 4. Вариант B — только IP, внутренняя CA Caddy

Let's Encrypt не выдаёт сертификаты на «голые» IP в LAN-сценарии удобно,
поэтому Caddy может выступать собственным доверенным центром:

```caddyfile
https://192.168.1.50 {
    tls internal
    reverse_proxy 127.0.0.1:8000
}
```

```bash
sudo systemctl reload caddy
```

Caddy сгенерирует корневой сертификат и лист на IP, автоматически его
продлевает. Корневой сертификат Caddy лежит в `/var/lib/caddy/.local/share/caddy/pki/authorities/local/root.crt`
— добавьте его в доверенные на своих устройствах (иначе браузеры будут
показывать предупреждение).

## 5. Вариант C — прямой HTTP (только доверенная LAN)

```bash
docker compose up -d          # порт 8000 уже опубликован
```

Откройте 8000 в firewall (см. раздел 2). учтите: трафик и JWT-токены
передаются открытым текстом — годится только для доверенной домашней сети.

## 6. Замечания

- **JWT через query** (`?token=<JWT>`) — используется медиа-плеерами;
  по HTTPS токен попадает в access-логи прокси. Отключите логирование
  query-строк в Caddy/nginx, если это важно.
- После переключения на HTTPS меняйте адрес в клиентах:
  web/desktop — `https://…`, Android — `HS_SERVER_URL` в настройках.
- `HS_SECRET_KEY` задайте явно (или следите за `data/secret.key`),
  чтобы сессии не сбрасывались после перезапуска.