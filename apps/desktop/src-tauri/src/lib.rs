pub mod commands;
pub mod document;
pub mod fs_util;
pub mod graph;
pub mod library;
pub mod project;
pub mod settings;
pub mod storage;

use std::sync::Mutex;

use tauri::{Manager, RunEvent};

use commands::{AppState, ConfigDir};
use library::Library;

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() -> tauri::Result<()> {
    let app = tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .setup(|app| {
            let library = Library::open(&app.path().app_data_dir()?)?;
            app.manage::<AppState>(Mutex::new(library));
            app.manage(ConfigDir(app.path().app_config_dir()?));
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            commands::list_projects,
            commands::create_project,
            commands::open_project,
            commands::apply_edits,
            commands::close_project,
            commands::read_pdf_bytes,
            commands::create_empty_graph,
            commands::remove_project,
            commands::reveal_project,
            commands::pick_pdf,
            commands::get_settings,
            commands::save_settings,
        ])
        .build(tauri::generate_context!())?;
    app.run(|app, event| {
        if let RunEvent::Exit = event
            && let Some(state) = app.try_state::<AppState>()
            && let Ok(mut library) = state.lock()
        {
            library.close_all();
        }
    });
    Ok(())
}
