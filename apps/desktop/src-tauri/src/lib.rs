pub mod document;
pub mod fs_util;
pub mod graph;
pub mod project;
pub mod storage;

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() -> tauri::Result<()> {
    tauri::Builder::default().run(tauri::generate_context!())
}
