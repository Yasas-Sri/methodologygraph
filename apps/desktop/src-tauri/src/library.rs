//! App-level state behind the Tauri commands: the library index, the projects root and the
//! graphs of open projects. Kept free of Tauri so it can be tested directly.

use std::collections::HashMap;
use std::fs;
use std::path::{Path, PathBuf};

use crate::graph::edit::EditOp;
use crate::graph::revisions::{GraphStore, StoreError};
use crate::graph::types::Graph;
use crate::graph::validate::Issue;
use crate::project::{self, OpenProject, PAPER_FILE, ProjectError, ProjectSummary};
use crate::storage::{Index, IndexError};

pub const INDEX_FILE: &str = "library.sqlite";
pub const PROJECTS_DIR: &str = "projects";

#[derive(Debug, thiserror::Error)]
pub enum LibraryError {
    #[error(transparent)]
    Project(#[from] ProjectError),
    #[error(transparent)]
    Store(#[from] StoreError),
    #[error(transparent)]
    Index(#[from] IndexError),
    #[error("project '{0}' has no graph yet")]
    NoGraph(String),
}

pub struct Library {
    root: PathBuf,
    index: Index,
    /// Graphs of projects with edits in this session, by project id.
    open: HashMap<String, GraphStore>,
}

impl Library {
    /// Open the library in `data_dir`. A missing index is rebuilt from the project folders.
    pub fn open(data_dir: &Path) -> Result<Self, LibraryError> {
        fs::create_dir_all(data_dir).map_err(|source| ProjectError::Io {
            path: data_dir.into(),
            source,
        })?;
        let db = data_dir.join(INDEX_FILE);
        let fresh = !db.exists();
        let mut index = Index::open(&db)?;
        let root = data_dir.join(PROJECTS_DIR);
        if fresh {
            let report = project::rebuild_index(&mut index, &root)?;
            for (dir, why) in &report.skipped {
                tracing::warn!("skipped project folder {}: {why}", dir.display());
            }
        }
        Ok(Self {
            root,
            index,
            open: HashMap::new(),
        })
    }

    pub fn list(&self) -> Result<Vec<ProjectSummary>, LibraryError> {
        Ok(project::list(&self.index)?)
    }

    pub fn create(&self, name: &str, pdf: &Path) -> Result<ProjectSummary, LibraryError> {
        Ok(project::create_from_pdf(
            &self.index,
            &self.root,
            name,
            pdf,
        )?)
    }

    pub fn open_project(&self, id: &str) -> Result<OpenProject, LibraryError> {
        Ok(project::open(&self.index, id)?)
    }

    /// Apply an edit batch to the project's graph (loaded on first edit).
    pub fn apply_edits(
        &mut self,
        id: &str,
        ops: &[EditOp],
    ) -> Result<(Graph, Vec<Issue>), LibraryError> {
        if !self.open.contains_key(id) {
            let dir = self.dir(id)?;
            let store = GraphStore::open(&dir)?.ok_or_else(|| LibraryError::NoGraph(id.into()))?;
            self.open.insert(id.to_string(), store);
        }
        let store = self
            .open
            .get_mut(id)
            .ok_or_else(|| LibraryError::NoGraph(id.into()))?;
        let warnings = store.apply(ops)?;
        Ok((store.graph().clone(), warnings))
    }

    /// Write the project's pending revision and forget it (project close).
    pub fn close(&mut self, id: &str) -> Result<(), LibraryError> {
        if let Some(mut store) = self.open.remove(id) {
            store.flush()?;
        }
        Ok(())
    }

    /// Close every open project (app exit). Keeps going past failures and logs them.
    pub fn close_all(&mut self) {
        for (id, mut store) in self.open.drain() {
            if let Err(e) = store.flush() {
                tracing::error!("could not write the last revision of {id}: {e}");
            }
        }
    }

    pub fn pdf_bytes(&self, id: &str) -> Result<Vec<u8>, LibraryError> {
        let path = self.dir(id)?.join(PAPER_FILE);
        fs::read(&path).map_err(|source| ProjectError::Io { path, source }.into())
    }

    fn dir(&self, id: &str) -> Result<PathBuf, LibraryError> {
        let entry = self
            .index
            .get(id)?
            .ok_or_else(|| ProjectError::NotFound(id.into()))?;
        Ok(PathBuf::from(entry.summary.path))
    }
}
