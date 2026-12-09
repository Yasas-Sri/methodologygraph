//! P1-01 acceptance: create/open/list, duplicate detection, index rebuild after deleting the DB.
//! (Atomic write has unit tests in src/fs_util.rs.)

use std::fs;
use std::path::{Path, PathBuf};

use methodgraph_lib::project::{self, ProjectError, ProjectStatus};
use methodgraph_lib::storage::Index;

fn repo_root() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR")).join("../../..")
}

fn hyre_pdf() -> PathBuf {
    repo_root().join("fixtures/papers/hyre-sample/paper.pdf")
}

/// A second, different "PDF" (only the header is checked on import).
fn other_pdf(dir: &Path) -> PathBuf {
    let p = dir.join("other.pdf");
    fs::write(&p, b"%PDF-1.7\n% tiny test file\n%%EOF\n").unwrap();
    p
}

struct Env {
    _tmp: tempfile::TempDir,
    root: PathBuf,
    db: PathBuf,
}

fn env() -> Env {
    let tmp = tempfile::tempdir().unwrap();
    Env {
        root: tmp.path().join("projects"),
        db: tmp.path().join("library.sqlite"),
        _tmp: tmp,
    }
}

#[test]
fn create_copies_the_pdf_writes_project_json_and_indexes_it() {
    let e = env();
    let index = Index::open(&e.db).unwrap();
    let original = fs::read(hyre_pdf()).unwrap();

    let p = project::create_from_pdf(&index, &e.root, "HyRe: sample", &hyre_pdf()).unwrap();
    assert!(p.id.starts_with("p_"));
    assert_eq!(p.name, "HyRe: sample");
    assert_eq!(p.status, ProjectStatus::Parsing);

    let dir = PathBuf::from(&p.path);
    assert_eq!(dir, e.root.join("HyRe_ sample"));
    assert_eq!(fs::read(dir.join("paper.pdf")).unwrap(), original);
    assert_eq!(
        fs::read(hyre_pdf()).unwrap(),
        original,
        "original untouched"
    );

    let file: project::ProjectFile =
        serde_json::from_slice(&fs::read(dir.join("project.json")).unwrap()).unwrap();
    assert_eq!(file.id, p.id);
    assert_eq!(file.format_version, project::FORMAT_VERSION);
    assert_eq!(file.paper.original_filename.as_deref(), Some("paper.pdf"));
    assert_eq!(file.paper.sha256.len(), 64);

    assert_eq!(project::list(&index).unwrap(), vec![p]);
}

#[test]
fn open_reads_document_and_graph_and_updates_status() {
    let e = env();
    let index = Index::open(&e.db).unwrap();
    let p = project::create_from_pdf(&index, &e.root, "HyRe", &hyre_pdf()).unwrap();

    let opened = project::open(&index, &p.id).unwrap();
    assert!(opened.document.is_none() && opened.graph.is_none());
    assert!(opened.project.last_opened.is_some());

    // Simulate parse + extraction by dropping the fixture files into the folder.
    let dir = PathBuf::from(&p.path);
    for (from, to) in [
        (
            "fixtures/papers/hyre-sample/normalized-document.json",
            project::DOCUMENT_FILE,
        ),
        (
            "fixtures/expected-graphs/hyre-sample.graph.json",
            project::GRAPH_FILE,
        ),
    ] {
        fs::create_dir_all(dir.join(to).parent().unwrap()).unwrap();
        fs::copy(repo_root().join(from), dir.join(to)).unwrap();
    }
    let opened = project::open(&index, &p.id).unwrap();
    assert_eq!(opened.project.status, ProjectStatus::Extracted);
    assert!(
        opened
            .project
            .paper_title
            .as_deref()
            .unwrap()
            .starts_with("HyRe:")
    );
    assert_eq!(opened.graph.unwrap().nodes.len(), 28);
    assert_eq!(
        project::list(&index).unwrap()[0].status,
        ProjectStatus::Extracted
    );

    assert!(matches!(
        project::open(&index, "p_missing"),
        Err(ProjectError::NotFound(_))
    ));
}

#[test]
fn rejects_non_pdfs_and_empty_files() {
    let e = env();
    let index = Index::open(&e.db).unwrap();
    for (name, bytes) in [
        ("empty.pdf", &b""[..]),
        ("note.pdf", &b"hello, not a pdf"[..]),
    ] {
        let path = e._tmp.path().join(name);
        fs::write(&path, bytes).unwrap();
        assert!(matches!(
            project::create_from_pdf(&index, &e.root, "x", &path),
            Err(ProjectError::NotPdf(_))
        ));
    }
    assert!(project::list(&index).unwrap().is_empty());
}

#[test]
fn detects_duplicate_papers_by_hash() {
    let e = env();
    let index = Index::open(&e.db).unwrap();
    let first = project::create_from_pdf(&index, &e.root, "HyRe", &hyre_pdf()).unwrap();

    // Same bytes under another name and path is still a duplicate.
    let copy = e._tmp.path().join("renamed.pdf");
    fs::copy(hyre_pdf(), &copy).unwrap();
    match project::create_from_pdf(&index, &e.root, "Again", &copy) {
        Err(ProjectError::Duplicate {
            existing_id,
            existing_name,
        }) => {
            assert_eq!(existing_id, first.id);
            assert_eq!(existing_name, "HyRe");
        }
        other => panic!("expected Duplicate, got {other:?}"),
    }
    assert_eq!(
        fs::read_dir(&e.root).unwrap().count(),
        1,
        "no folder for the duplicate"
    );

    // Same name, different paper: a second folder.
    let second =
        project::create_from_pdf(&index, &e.root, "HyRe", &other_pdf(e._tmp.path())).unwrap();
    assert_eq!(PathBuf::from(&second.path), e.root.join("HyRe (2)"));
    assert_eq!(project::list(&index).unwrap().len(), 2);
}

#[test]
fn index_is_rebuilt_from_folders_after_deleting_the_db() {
    let e = env();
    let (a, b) = {
        let index = Index::open(&e.db).unwrap();
        let a = project::create_from_pdf(&index, &e.root, "HyRe", &hyre_pdf()).unwrap();
        let b =
            project::create_from_pdf(&index, &e.root, "Other", &other_pdf(e._tmp.path())).unwrap();
        (a, b)
    };
    // A folder that isn't a project, and one with a broken project.json.
    fs::create_dir_all(e.root.join("random folder")).unwrap();
    fs::create_dir_all(e.root.join("broken")).unwrap();
    fs::write(e.root.join("broken/project.json"), b"{ not json").unwrap();

    fs::remove_file(&e.db).unwrap();
    let mut index = Index::open(&e.db).unwrap();
    assert!(project::list(&index).unwrap().is_empty());

    let report = project::rebuild_index(&mut index, &e.root).unwrap();
    assert_eq!(report.indexed, 2);
    assert_eq!(report.skipped.len(), 1);
    assert!(report.skipped[0].0.ends_with("broken"));

    let mut ids: Vec<_> = project::list(&index)
        .unwrap()
        .into_iter()
        .map(|p| (p.id, p.path))
        .collect();
    ids.sort();
    let mut want = vec![(a.id.clone(), a.path), (b.id, b.path)];
    want.sort();
    assert_eq!(ids, want);

    // Duplicate detection works again from the rebuilt index.
    assert!(matches!(
        project::create_from_pdf(&index, &e.root, "x", &hyre_pdf()),
        Err(ProjectError::Duplicate { existing_id, .. }) if existing_id == a.id
    ));
}

#[test]
fn rebuild_keeps_last_opened_for_known_projects() {
    let e = env();
    let mut index = Index::open(&e.db).unwrap();
    let p = project::create_from_pdf(&index, &e.root, "HyRe", &hyre_pdf()).unwrap();
    let opened_at = project::open(&index, &p.id).unwrap().project.last_opened;
    project::rebuild_index(&mut index, &e.root).unwrap();
    assert_eq!(project::list(&index).unwrap()[0].last_opened, opened_at);
}
