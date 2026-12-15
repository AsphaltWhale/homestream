// Homestream desktop shell (Tauri v2).
//
// The app is a thin wrapper around the SPA served by the Homestream server:
// on first launch the window shows a local "connect" page (ui/index.html);
// the entered server URL is stored in the app config and the window is
// navigated to the server. The Rust side adds what a browser tab cannot:
// system tray, autostart on login, global hotkeys (media keys and
// Ctrl+Alt+P/←/→) and a desktop notification when the server finishes
// scanning the library.

use std::collections::HashMap;
use std::path::PathBuf;
use std::time::Duration;

use global_hotkey::hotkey::{Code, HotKey, Modifiers};
use global_hotkey::{GlobalHotKeyEvent, GlobalHotKeyManager, HotKeyState};
use tauri::menu::{Menu, MenuItem, PredefinedMenuItem};
use tauri::tray::{TrayIconBuilder, TrayIconEvent};
use tauri::{image::Image, Manager, Url};
use tauri_plugin_autostart::{ManagerExt, MacosLauncher};
use tauri_plugin_notification::NotificationExt;

/// Persisted app settings (`config.json` in the app config directory).
#[derive(Debug, Default, serde::Deserialize, serde::Serialize)]
struct Config {
    server_url: Option<String>,
}

/// The URL the window was created with (the local connect page), kept so
/// "Изменить сервер…" can navigate back to it.
struct StartupUrl(Option<Url>);

fn config_path(app: &tauri::AppHandle) -> tauri::Result<PathBuf> {
    Ok(app.path().app_config_dir()?.join("config.json"))
}

fn load_config(app: &tauri::AppHandle) -> Config {
    let Ok(path) = config_path(app) else {
        return Config::default();
    };
    std::fs::read(path)
        .ok()
        .and_then(|bytes| serde_json::from_slice(&bytes).ok())
        .unwrap_or_default()
}

fn save_config(app: &tauri::AppHandle, cfg: &Config) -> tauri::Result<()> {
    let path = config_path(app)?;
    if let Some(dir) = path.parent() {
        std::fs::create_dir_all(dir)?;
    }
    let bytes = serde_json::to_vec_pretty(cfg).map_err(tauri::Error::Json)?;
    std::fs::write(path, bytes)?;
    Ok(())
}

/// Trim, add a scheme when missing (http:// by default — LAN servers are
/// usually plain HTTP until the M6 HTTPS deploy) and strip trailing slashes.
fn normalize_server_url(raw: &str) -> Result<String, String> {
    let mut s = raw.trim().trim_end_matches('/').to_string();
    if s.is_empty() {
        return Err("Укажите адрес сервера".to_string());
    }
    if !s.starts_with("http://") && !s.starts_with("https://") {
        s = format!("http://{s}");
    }
    let parsed: Url = s.parse().map_err(|_| "Некорректный адрес сервера".to_string())?;
    Ok(parsed.as_str().trim_end_matches('/').to_string())
}

fn show_main(app: &tauri::AppHandle) {
    if let Some(win) = app.get_webview_window("main") {
        let _ = win.show();
        let _ = win.unminimize();
        let _ = win.set_focus();
    }
}

/// Forward a player action into the loaded page. The SPA listens for the
/// `hs-hk` CustomEvent (web/src/lib/media.js), so this works regardless of
/// which origin the window currently shows.
fn dispatch_hotkey(app: &tauri::AppHandle, action: &str) {
    if let Some(win) = app.get_webview_window("main") {
        let _ = win.eval(&format!(
            "window.dispatchEvent(new CustomEvent('hs-hk', {{ detail: '{action}' }}))"
        ));
    }
}

/// Forget the stored server and go back to the connect page.
fn change_server(app: &tauri::AppHandle) {
    save_config(app, &Config::default()).ok();
    if let Some(win) = app.get_webview_window("main") {
        if let Some(url) = app.state::<StartupUrl>().0.clone() {
            let _ = win.navigate(url);
        }
    }
    show_main(app);
}

/// Called by the connect page (ui/index.html): validates the URL, probes
/// /api/health, persists it and navigates the window to the server.
#[tauri::command]
async fn save_server_url(app: tauri::AppHandle, url: String) -> Result<(), String> {
    let url = normalize_server_url(&url)?;
    let client = reqwest::Client::builder()
        .timeout(Duration::from_secs(5))
        .build()
        .map_err(|e| e.to_string())?;
    let resp = client
        .get(format!("{url}/api/health"))
        .send()
        .await
        .map_err(|e| format!("Сервер недоступен: {e}"))?;
    if !resp.status().is_success() {
        return Err(format!("Сервер ответил: {}", resp.status()));
    }
    save_config(&app, &Config { server_url: Some(url.clone()) }).map_err(|e| e.to_string())?;
    let win = app.get_webview_window("main").ok_or("Окно не найдено")?;
    let target = url.parse::<Url>().map_err(|e| e.to_string())?;
    win.navigate(target).map_err(|e| e.to_string())?;
    Ok(())
}

/// `GET /api/library/scan-status` response (server/app/scanstate.py).
#[derive(serde::Deserialize)]
struct ScanStatus {
    #[serde(default)]
    running: bool,
    #[serde(default)]
    last_stats: Option<ScanStats>,
}

#[derive(serde::Deserialize)]
struct ScanStats {
    #[serde(default)]
    added: u64,
    #[serde(default)]
    updated: u64,
    #[serde(default)]
    removed: u64,
    #[serde(default)]
    errors: u64,
}

/// Poll the server's scan-status endpoint for the lifetime of the app and
/// fire a desktop notification when a running scan finishes.
fn spawn_scan_poller(app: tauri::AppHandle) {
    tauri::async_runtime::spawn(async move {
        let Ok(client) = reqwest::Client::builder()
            .timeout(Duration::from_secs(6))
            .build()
        else {
            return;
        };
        let mut was_running = false;
        loop {
            tokio::time::sleep(Duration::from_secs(15)).await;
            let Some(base) = load_config(&app).server_url else {
                was_running = false;
                continue;
            };
            let Ok(resp) = client
                .get(format!("{base}/api/library/scan-status"))
                .send()
                .await
            else {
                continue;
            };
            let Ok(status) = resp.json::<ScanStatus>().await else {
                continue;
            };
            if status.running {
                was_running = true;
                continue;
            }
            if !was_running {
                continue; // the scan was not observed running — nothing to announce
            }
            was_running = false;
            let body = match status.last_stats {
                Some(s) => {
                    let mut text = format!(
                        "Добавлено: {} · Обновлено: {} · Удалено: {}",
                        s.added, s.updated, s.removed
                    );
                    if s.errors > 0 {
                        text.push_str(&format!(" · Ошибок: {}", s.errors));
                    }
                    text
                }
                None => "Библиотека просканиана".to_string(),
            };
            let _ = app
                .notification()
                .builder()
                .title("Homestream — сканирование завершено")
                .body(body)
                .show();
        }
    });
}

/// Global hotkeys: media keys plus Ctrl+Alt fallbacks for keyboards without
/// them. Actions are dispatched into the page as `hs-hk` CustomEvents.
fn setup_hotkeys(app: &tauri::AppHandle) -> Result<(), String> {
    let manager = GlobalHotKeyManager::new().map_err(|e| e.to_string())?;
    let ctrl_alt = Modifiers::CONTROL | Modifiers::ALT;
    let defs = [
        (HotKey::new(None, Code::MediaPlayPause), "playpause"),
        (HotKey::new(None, Code::MediaTrackNext), "next"),
        (HotKey::new(None, Code::MediaTrackPrevious), "prev"),
        (HotKey::new(Some(ctrl_alt), Code::KeyP), "playpause"),
        (HotKey::new(Some(ctrl_alt), Code::ArrowRight), "next"),
        (HotKey::new(Some(ctrl_alt), Code::ArrowLeft), "prev"),
    ];
    let mut actions: HashMap<u32, &'static str> = HashMap::new();
    let mut keys = Vec::with_capacity(defs.len());
    for (hotkey, action) in defs {
        actions.insert(hotkey.id(), action);
        keys.push(hotkey);
    }
    manager.register_all(&keys).map_err(|e| e.to_string())?;
    // The manager owns the platform registrations — keep it alive forever.
    std::mem::forget(manager);

    let app = app.clone();
    GlobalHotKeyEvent::set_event_handler(Some(move |event: GlobalHotKeyEvent| {
        if event.state != HotKeyState::Pressed {
            return;
        }
        if let Some(action) = actions.get(&event.id) {
            dispatch_hotkey(&app, action);
        }
    }));
    Ok(())
}

fn setup_tray(app: &tauri::AppHandle) -> tauri::Result<()> {
    let icon = Image::from_bytes(include_bytes!("../icons/32x32.png"))?;
    let menu = Menu::new(app)?;
    let open = MenuItem::new(app, "Открыть Homestream", true, None::<&str>)?;
    let playpause = MenuItem::new(app, "Воспроизведение / пауза", true, None::<&str>)?;
    let autostart = MenuItem::new(app, "Запускать при входе", true, None::<&str>)?;
    let change = MenuItem::new(app, "Изменить сервер…", true, None::<&str>)?;
    let quit = MenuItem::new(app, "Выход", true, None::<&str>)?;
    let sep1 = PredefinedMenuItem::separator(app)?;
    let sep2 = PredefinedMenuItem::separator(app)?;
    menu.append_items(&[&open, &playpause, &sep1, &autostart, &change, &sep2, &quit])?;

    let click_app = app.clone();
    TrayIconBuilder::new()
        .icon(icon)
        .tooltip("Homestream")
        .menu(&menu)
        .show_menu_on_left_click(false)
        .on_menu_event(move |app, event| match event.id().0.as_str() {
            "open" => show_main(app),
            "playpause" => dispatch_hotkey(app, "playpause"),
            "autostart" => {
                let manager = app.autolaunch();
                let enabled = manager.is_enabled().unwrap_or(false);
                let body =
                    match if enabled { manager.disable() } else { manager.enable() } {
                        Ok(()) => {
                            if enabled {
                                "Автоматический запуск выключен"
                            } else {
                                "Автоматический запуск включён"
                            }
                        }
                        Err(e) => {
                            eprintln!("autostart toggle failed: {e}");
                            return;
                        }
                    };
                let _ = app
                    .notification()
                    .builder()
                    .title("Homestream")
                    .body(body)
                    .show();
            }
            "change-server" => change_server(app),
            "quit" => app.exit(0),
            _ => {}
        })
        .on_tray_icon_event(move |_tray, event| {
            // Any tray click shows the window; the menu opens on right click.
            if matches!(event, TrayIconEvent::Click { .. }) {
                show_main(&click_app);
            }
        })
        .build(app)?;
    Ok(())
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_notification::init())
        .plugin(tauri_plugin_autostart::init(MacosLauncher::LaunchAgent, None))
        .on_window_event(|window, event| {
            // Closing the window hides it to the tray instead of quitting;
            // "Выход" in the tray menu is the only way to exit.
            if let tauri::WindowEvent::CloseRequested { api, .. } = event {
                api.prevent_close();
                let _ = window.hide();
            }
        })
        .invoke_handler(tauri::generate_handler![save_server_url])
        .setup(|app| {
            let handle = app.handle().clone();
            let win = handle.get_webview_window("main");
            // Remember the local connect-page URL for "Изменить сервер…".
            let startup = win.as_ref().and_then(|w| w.url().ok());
            handle.manage(StartupUrl(startup));

            setup_tray(&handle)?;
            if let Err(e) = setup_hotkeys(&handle) {
                eprintln!("global hotkeys unavailable: {e}");
            }
            spawn_scan_poller(handle.clone());

            // With a saved server: skip the connect page. The window starts
            // hidden (tauri.conf.json) and is shown once the decision is made.
            if let Some(url) = load_config(&handle).server_url {
                if let (Some(win), Ok(target)) = (&win, url.parse::<Url>()) {
                    let _ = win.navigate(target);
                }
            }
            if let Some(win) = win {
                let _ = win.show();
            }
            Ok(())
        })
        .run(tauri::generate_context!())
        .expect("error while running Homestream");
}

fn main() {
    run()
}