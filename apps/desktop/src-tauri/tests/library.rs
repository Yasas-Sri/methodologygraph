//! P1-03 acceptance (Rust side): create → open → apply edit → close → reopen, through the same
//! `Library` the Tauri commands call; plus the `{code, message}` error mapping.

use std::fs;
use std::path::{Path, PathBuf};

use methodgraph_lib::commands::CommandError;
use methodgraph_lib::graph::edit::EditOp;
use methodgraph_lib::graph::revisions::{CURRENT_FILE, DOCUMENT_FILE, REVISIONS_DIR};
use methodgraph_lib::library::{INDEX_FILE, Library, LibraryError};
use methodgraph_lib::project::ProjectStatus;
use serde_json::json;

fn repo() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR")).join("../../..")
}

fn edit(name: &str) -> Vec<EditOp> {
    serde_json::from_value(
        json!([{"op": "update_node", "id": "comp_bm25", "patch": {"name": name}}]),
    )
    .unwrap()
}

fn code(e: LibraryError) -> &'static str {
    CommandError::from(e).code
}

#[test]
fn create_open_edit_close_reopen_round_trip() {
    let data = tempfile::tempdir().unwrap();
    let pdf = repo().join("fixtures/papers/hyre-sample/paper.pdf");

    let id = {
        let mut lib = Library::open(data.path()).unwrap();
        let p = lib.create("HyRe", &pdf).unwrap();
        assert_eq!(lib.pdf_bytes(&p.id).unwrap(), fs::read(&pdf).unwrap());
        assert_eq!(
            code(lib.apply_edits(&p.id, &edit("x")).unwrap_err()),
            "no_graph"
        );

        // Parsing and extraction don't exist yet (P1-07+): drop the fixture outputs in place.
        let dir = PathBuf::from(&p.path);
        for (from, to) in [
            (
                "fixtures/papers/hyre-sample/normalized-document.json",
                DOCUMENT_FILE,
            ),
            (
                "fixtures/expected-graphs/hyre-sample.graph.json",
                CURRENT_FILE,
            ),
        ] {
            fs::create_dir_all(dir.join(to).parent().unwrap()).unwrap();
            fs::copy(repo().join(from), dir.join(to)).unwrap();
        }

        let opened = lib.open_project(&p.id).unwrap();
        assert_eq!(opened.project.status, ProjectStatus::Extracted);
        let (graph, _warnings) = lib.apply_edits(&p.id, &edit("BM25 edited")).unwrap();
        assert!(graph.nodes.iter().any(|n| n.name == "BM25 edited"));
        lib.close(&p.id).unwrap();
        let revisions = fs::read_dir(dir.join(REVISIONS_DIR)).unwrap().count();
        assert_eq!(revisions, 2, "fixture revision + the edit");
        p.id
    };

    // A new session (app restart) sees the edit.
    let lib = Library::open(data.path()).unwrap();
    let reopened = lib.open_project(&id).unwrap();
    let node = reopened
        .graph
        .unwrap()
        .nodes
        .into_iter()
        .find(|n| n.id == "comp_bm25")
        .unwrap();
    assert_eq!(node.name, "BM25 edited");
    assert_eq!(serde_json::to_value(node.review_status).unwrap(), "edited");
}

#[test]
fn missing_index_is_rebuilt_on_startup() {
    let data = tempfile::tempdir().unwrap();
    let pdf = repo().join("fixtures/papers/hyre-sample/paper.pdf");
    let id = Library::open(data.path())
        .unwrap()
        .create("HyRe", &pdf)
        .unwrap()
        .id;
    fs::remove_file(data.path().join(INDEX_FILE)).unwrap();
    let lib = Library::open(data.path()).unwrap();
    assert_eq!(lib.list().unwrap()[0].id, id);
}

#[test]
fn errors_map_to_codes() {
    let data = tempfile::tempdir().unwrap();
    let mut lib = Library::open(data.path()).unwrap();
    let not_pdf = data.path().join("x.pdf");
    fs::write(&not_pdf, b"nope").unwrap();
    assert_eq!(code(lib.create("x", &not_pdf).unwrap_err()), "not_pdf");
    let pdf = repo().join("fixtures/papers/hyre-sample/paper.pdf");
    let p = lib.create("HyRe", &pdf).unwrap();
    assert_eq!(code(lib.create("again", &pdf).unwrap_err()), "duplicate");
    assert_eq!(code(lib.open_project("p_nope").unwrap_err()), "not_found");

    let dir = PathBuf::from(&p.path);
    fs::create_dir_all(dir.join("graph")).unwrap();
    fs::copy(
        repo().join("fixtures/expected-graphs/hyre-sample.graph.json"),
        dir.join(CURRENT_FILE),
    )
    .unwrap();
    let bad: Vec<EditOp> = serde_json::from_value(
        json!([{"op": "update_edge", "id": "e_01", "patch": {"target": "nowhere"}}]),
    )
    .unwrap();
    assert_eq!(
        code(lib.apply_edits(&p.id, &bad).unwrap_err()),
        "invalid_edit"
    );
    let missing: Vec<EditOp> =
        serde_json::from_value(json!([{"op": "delete_node", "id": "nope"}])).unwrap();
    assert_eq!(
        code(lib.apply_edits(&p.id, &missing).unwrap_err()),
        "bad_edit"
    );
}
