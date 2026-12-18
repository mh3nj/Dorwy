//! System tray icon. Always present, so "close to tray" (see
//! startup_settings.rs) always has somewhere to go back from: Show
//! re-displays the main window, Quit exits the app for real.

use tauri::{
    menu::{Menu, MenuItem},
    tray::TrayIconBuilder,
    Manager,
};

pub fn create_tray(app: tauri::AppHandle) {
    let show = MenuItem::with_id(&app, "show", "Show", true, None::<&str>)
        .expect("failed to create tray Show item");
    let quit = MenuItem::with_id(&app, "quit", "Quit", true, None::<&str>)
        .expect("failed to create tray Quit item");
    let menu = Menu::with_items(&app, &[&show, &quit])
        .expect("failed to create tray menu");

    let icon = app
        .default_window_icon()
        .cloned()
        .expect("app has no default icon — check tauri.conf.json's bundle.icon list");

    TrayIconBuilder::with_id("main-tray")
        .icon(icon)
        .menu(&menu)
        .show_menu_on_left_click(true)
        .on_menu_event(|app, event| match event.id.as_ref() {
            "show" => {
                if let Some(window) = app.get_webview_window("main") {
                    let _ = window.show();
                    let _ = window.unminimize();
                    let _ = window.set_focus();
                }
            }
            "quit" => {
                app.exit(0);
            }
            _ => {}
        })
        .build(&app)
        .expect("failed to build tray icon");
}
