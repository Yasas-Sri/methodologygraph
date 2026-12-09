//! Tauri commands: thin wrappers over `Library`. Errors reach the UI as `{code, message}`.
//! Every command here must also be listed in build.rs and capabilities/default.json.

use std::path::PathBuf;
use std::sync::{Mutex, MutexGuard};

use serde::Serialize;
use tauri::State;
use tauri::ipc::Response;

use crate::graph::edit::{EditError, EditOp};
use crate::graph::revisions::StoreError;
use crate::graph::types::Graph;
use crate::graph::validate::Issue;
use crate::library::{Library, LibraryError};
use crate::project::{OpenProject, ProjectError, ProjectSummary};

pub type AppState = Mutex<Library>;

/// Matches `BackendError` in `src/lib/backend/tauri/TauriBackend.ts`.
#[derive(Debug, Serialize)]
pub struct CommandError {
    pub code: &'static str,
    pub message: String,
}

impl From<LibraryError> for CommandError {
    fn from(e: LibraryError) -> Self {
        let code = match &e {
            LibraryError::Project(ProjectError::NotPdf(_)) => "not_pdf",
            LibraryError::Project(ProjectError::Duplicate { .. }) => "duplicate",
            LibraryError::Project(ProjectError::NotFound(_)) => "not_found",
            LibraryError::NoGraph(_) => "no_graph",
            LibraryError::Store(StoreError::Edit(EditError::Invalid(_))) => "invalid_edit",
            LibraryError::Store(StoreError::Edit(_)) => "bad_edit",
            LibraryError::Project(ProjectError::Io { .. })
            | LibraryError::Store(StoreError::Io { .. }) => "io",
            _ => "internal",
        };
        if code == "internal" || code == "io" {
            tracing::error!("{e}");
        }
        Self {
            code,
            message: e.to_string(),
        }
    }
}

fn lock<'a>(state: &'a State<'_, AppState>) -> Result<MutexGuard<'a, Library>, CommandError> {
    state.lock().map_err(|_| CommandError {
        code: "internal",
        message: "library state is poisoned".into(),
    })
}

#[derive(Serialize)]
pub struct ApplyResult {
    graph: Graph,
    warnings: Vec<Issue>,
}

#[tauri::command]
pub async fn list_projects(
    state: State<'_, AppState>,
) -> Result<Vec<ProjectSummary>, CommandError> {
    Ok(lock(&state)?.list()?)
}

#[tauri::command]
pub async fn create_project(
    state: State<'_, AppState>,
    name: String,
    pdf_path: PathBuf,
) -> Result<ProjectSummary, CommandError> {
    Ok(lock(&state)?.create(&name, &pdf_path)?)
}

#[tauri::command]
pub async fn open_project(
    state: State<'_, AppState>,
    id: String,
) -> Result<OpenProject, CommandError> {
    Ok(lock(&state)?.open_project(&id)?)
}

#[tauri::command]
pub async fn apply_edits(
    state: State<'_, AppState>,
    project_id: String,
    ops: Vec<EditOp>,
) -> Result<ApplyResult, CommandError> {
    let (graph, warnings) = lock(&state)?.apply_edits(&project_id, &ops)?;
    Ok(ApplyResult { graph, warnings })
}

#[tauri::command]
pub async fn close_project(
    state: State<'_, AppState>,
    project_id: String,
) -> Result<(), CommandError> {
    Ok(lock(&state)?.close(&project_id)?)
}

/// Raw bytes (an ArrayBuffer in JS), not a JSON array of numbers.
#[tauri::command]
pub async fn read_pdf_bytes(
    state: State<'_, AppState>,
    project_id: String,
) -> Result<Response, CommandError> {
    Ok(Response::new(lock(&state)?.pdf_bytes(&project_id)?))
}
