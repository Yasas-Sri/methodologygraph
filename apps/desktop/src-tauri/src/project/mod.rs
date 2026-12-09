//! Projects: one folder per paper (architecture.md §7). The folder is canonical; the SQLite
//! index (`storage`) only lists projects and is rebuilt from folders when lost (ADR 0007).

use std::fs;
use std::path::{Path, PathBuf};
use std::time::SystemTime;

use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};

use crate::document::Document;
use crate::fs_util::atomic_write;
use crate::graph::types::Graph;
use crate::storage::{Index, IndexEntry, IndexError};

pub const PROJECT_FILE: &str = "project.json";
pub const PAPER_FILE: &str = "paper.pdf";
pub const DOCUMENT_FILE: &str = "document/normalized-document.json";
pub const GRAPH_FILE: &str = "graph/current.json";
/// Version of the project folder format (`project.json`), not of the graph schema.
pub const FORMAT_VERSION: &str = "1.0";

#[derive(Debug, thiserror::Error)]
pub enum ProjectError {
    #[error("{path}: {source}")]
    Io {
        path: PathBuf,
        source: std::io::Error,
    },
    #[error("{path}: invalid JSON: {source}")]
    Json {
        path: PathBuf,
        source: serde_json::Error,
    },
    #[error("{0} is not a PDF (it doesn't start with %PDF-)")]
    NotPdf(PathBuf),
    #[error("this PDF is already in the library as '{existing_name}'")]
    Duplicate {
        existing_id: String,
        existing_name: String,
    },
    #[error("no project with id '{0}'")]
    NotFound(String),
    #[error(transparent)]
    Index(#[from] IndexError),
}

fn io(path: &Path) -> impl FnOnce(std::io::Error) -> ProjectError + '_ {
    move |source| ProjectError::Io {
        path: path.to_path_buf(),
        source,
    }
}

/// Matches `ProjectStatus` in the UI's `Backend.ts`.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum ProjectStatus {
    /// Imported, no normalized document yet.
    Parsing,
    /// Parsed, no graph yet.
    Ready,
    Extracting,
    Extracted,
}

impl ProjectStatus {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Parsing => "parsing",
            Self::Ready => "ready",
            Self::Extracting => "extracting",
            Self::Extracted => "extracted",
        }
    }

    pub fn parse(s: &str) -> Option<Self> {
        [
            Self::Parsing,
            Self::Ready,
            Self::Extracting,
            Self::Extracted,
        ]
        .into_iter()
        .find(|v| v.as_str() == s)
    }
}

/// Matches `ProjectSummary` in `Backend.ts`.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct ProjectSummary {
    pub id: String,
    pub name: String,
    pub path: String,
    pub paper_title: Option<String>,
    pub authors: Vec<String>,
    pub status: ProjectStatus,
    pub last_opened: Option<String>,
}

/// `project.json`. Only Rust reads it, so it has no JSON Schema of its own.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ProjectFile {
    pub format_version: String,
    pub id: String,
    pub name: String,
    pub created_at: String,
    pub app_version: String,
    pub paper: PaperInfo,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PaperInfo {
    pub sha256: String,
    /// File name of the imported PDF, for display. The original is never modified.
    pub original_filename: Option<String>,
}

/// Matches `OpenProject` in `Backend.ts`.
#[derive(Debug, Clone, Serialize)]
pub struct OpenProject {
    pub project: ProjectSummary,
    pub document: Option<Document>,
    pub graph: Option<Graph>,
}

fn now() -> String {
    humantime::format_rfc3339_seconds(SystemTime::now()).to_string()
}

fn sha256_hex(bytes: &[u8]) -> String {
    Sha256::digest(bytes)
        .iter()
        .map(|b| format!("{b:02x}"))
        .collect()
}

/// Folder name from a project name: letters, digits, space, `-`, `_` and `.` survive.
fn folder_name(name: &str) -> String {
    let cleaned: String = name
        .chars()
        .map(|c| {
            if c.is_alphanumeric() || " -_.".contains(c) {
                c
            } else {
                '_'
            }
        })
        .collect();
    let cleaned = cleaned.trim().trim_matches('.').trim();
    if !cleaned.chars().any(char::is_alphanumeric) {
        return "project".into();
    }
    cleaned.chars().take(80).collect()
}

fn read_json<T: serde::de::DeserializeOwned>(path: &Path) -> Result<Option<T>, ProjectError> {
    match fs::read(path) {
        Ok(bytes) => {
            serde_json::from_slice(&bytes)
                .map(Some)
                .map_err(|source| ProjectError::Json {
                    path: path.to_path_buf(),
                    source,
                })
        }
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(None),
        Err(e) => Err(io(path)(e)),
    }
}

/// Import a PDF as a new project under `root` (extraction-pipeline.md E1): check the `%PDF-`
/// header, hash it, refuse duplicates, copy it, write `project.json`, add it to the index.
pub fn create_from_pdf(
    index: &Index,
    root: &Path,
    name: &str,
    pdf: &Path,
) -> Result<ProjectSummary, ProjectError> {
    let bytes = fs::read(pdf).map_err(io(pdf))?;
    if !bytes.starts_with(b"%PDF-") {
        return Err(ProjectError::NotPdf(pdf.to_path_buf()));
    }
    let sha = sha256_hex(&bytes);
    if let Some(existing) = index.find_by_hash(&sha)? {
        return Err(ProjectError::Duplicate {
            existing_id: existing.summary.id,
            existing_name: existing.summary.name,
        });
    }

    fs::create_dir_all(root).map_err(io(root))?;
    let dir = create_unique_dir(root, &folder_name(name))?;
    let result = (|| {
        let created_at = now();
        let file = ProjectFile {
            format_version: FORMAT_VERSION.into(),
            id: format!(
                "p_{}",
                &sha256_hex(format!("{sha}|{created_at}|{}", dir.display()).as_bytes())[..16]
            ),
            name: name.trim().to_string(),
            created_at,
            app_version: env!("CARGO_PKG_VERSION").into(),
            paper: PaperInfo {
                sha256: sha,
                original_filename: pdf.file_name().map(|n| n.to_string_lossy().into_owned()),
            },
        };
        let paper = dir.join(PAPER_FILE);
        atomic_write(&paper, &bytes).map_err(io(&paper))?;
        write_project_file(&dir, &file)?;
        let entry = read_entry(&dir)?;
        index.upsert(&entry)?;
        Ok(entry.summary)
    })();
    if result.is_err() {
        let _ = fs::remove_dir_all(&dir); // don't leave a half-made project behind
    }
    result
}

fn create_unique_dir(root: &Path, base: &str) -> Result<PathBuf, ProjectError> {
    for n in 1.. {
        let dir = root.join(if n == 1 {
            base.to_string()
        } else {
            format!("{base} ({n})")
        });
        match fs::create_dir(&dir) {
            Ok(()) => return Ok(dir),
            Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => continue,
            Err(e) => return Err(io(&dir)(e)),
        }
    }
    unreachable!("1.. never ends")
}

fn write_project_file(dir: &Path, file: &ProjectFile) -> Result<(), ProjectError> {
    let path = dir.join(PROJECT_FILE);
    let mut json = serde_json::to_vec_pretty(file).map_err(|source| ProjectError::Json {
        path: path.clone(),
        source,
    })?;
    json.push(b'\n');
    atomic_write(&path, &json).map_err(io(&path))
}

pub fn read_project_file(dir: &Path) -> Result<ProjectFile, ProjectError> {
    let path = dir.join(PROJECT_FILE);
    read_json(&path)?.ok_or_else(|| {
        io(&path)(std::io::Error::new(
            std::io::ErrorKind::NotFound,
            "not a project folder",
        ))
    })
}

/// Read what the index needs from a project folder; status and title come from its files.
pub fn read_entry(dir: &Path) -> Result<IndexEntry, ProjectError> {
    let file = read_project_file(dir)?;
    let document: Option<Document> = read_json(&dir.join(DOCUMENT_FILE))?;
    let has_graph = dir.join(GRAPH_FILE).is_file();
    Ok(IndexEntry {
        summary: ProjectSummary {
            id: file.id,
            name: file.name,
            path: dir.to_string_lossy().into_owned(),
            authors: document
                .as_ref()
                .map(|d| d.metadata.authors.clone())
                .unwrap_or_default(),
            paper_title: document.and_then(|d| d.metadata.title),
            status: if has_graph {
                ProjectStatus::Extracted
            } else if dir.join(DOCUMENT_FILE).is_file() {
                ProjectStatus::Ready
            } else {
                ProjectStatus::Parsing
            },
            last_opened: None,
        },
        paper_sha256: file.paper.sha256,
        created_at: file.created_at,
    })
}

/// Open a project: its summary, normalized document and current graph (either may be absent).
pub fn open(index: &Index, id: &str) -> Result<OpenProject, ProjectError> {
    let known = index
        .get(id)?
        .ok_or_else(|| ProjectError::NotFound(id.into()))?;
    let dir = PathBuf::from(&known.summary.path);
    let mut entry = read_entry(&dir)?;
    entry.summary.last_opened = Some(now());
    index.upsert(&entry)?;
    Ok(OpenProject {
        project: entry.summary,
        document: read_json(&dir.join(DOCUMENT_FILE))?,
        graph: read_json(&dir.join(GRAPH_FILE))?,
    })
}

pub fn list(index: &Index) -> Result<Vec<ProjectSummary>, ProjectError> {
    Ok(index.list()?.into_iter().map(|e| e.summary).collect())
}

#[derive(Debug, Default)]
pub struct RebuildReport {
    pub indexed: usize,
    /// Folders with a `project.json` that couldn't be read, and why.
    pub skipped: Vec<(PathBuf, String)>,
}

/// Rebuild the index from the project folders under `root` (folders without `project.json`
/// are ignored). `last_opened` survives for projects the index already knew.
pub fn rebuild_index(index: &mut Index, root: &Path) -> Result<RebuildReport, ProjectError> {
    let mut report = RebuildReport::default();
    let mut entries = Vec::new();
    let dirs = match fs::read_dir(root) {
        Ok(d) => d,
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => {
            index.replace_all(&[])?;
            return Ok(report);
        }
        Err(e) => return Err(io(root)(e)),
    };
    let mut paths: Vec<PathBuf> = dirs.filter_map(|d| d.ok().map(|d| d.path())).collect();
    paths.sort();
    for dir in paths.into_iter().filter(|p| p.join(PROJECT_FILE).is_file()) {
        match read_entry(&dir) {
            Ok(e) => entries.push(e),
            Err(e) => report.skipped.push((dir, e.to_string())),
        }
    }
    report.indexed = entries.len();
    index.replace_all(&entries)?;
    Ok(report)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn folder_names_are_safe() {
        assert_eq!(folder_name("HyRe: retrieval/QA"), "HyRe_ retrieval_QA");
        assert_eq!(folder_name("  ../.. "), "project");
        assert_eq!(folder_name(""), "project");
        assert_eq!(folder_name("Kestrel v2"), "Kestrel v2");
    }

    #[test]
    fn status_round_trips_through_its_string() {
        for s in [
            ProjectStatus::Parsing,
            ProjectStatus::Ready,
            ProjectStatus::Extracting,
            ProjectStatus::Extracted,
        ] {
            assert_eq!(ProjectStatus::parse(s.as_str()), Some(s));
            assert_eq!(serde_json::to_value(s).unwrap(), s.as_str());
        }
    }
}
