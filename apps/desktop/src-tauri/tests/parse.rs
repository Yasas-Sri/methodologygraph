//! P2-05 acceptance: importing the HyRe PDF and parsing it in the real worker yields an outline
//! matching the fixture's sections. Uses PyMuPDF (fast); the Docling parser is covered by the
//! worker's slow tests on the same fixture. Needs the worker venv (`uv sync`).

use std::path::{Path, PathBuf};
use std::sync::mpsc::channel;
use std::sync::{Arc, Mutex};
use std::time::Duration;

use methodgraph_lib::jobs::Supervisor;
use methodgraph_lib::library::{Library, LibraryError};
use methodgraph_lib::settings::Parser;
use methodgraph_lib::worker::{WorkerCommand, WorkerEvent};
use serde_json::Value;

fn repo() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR")).join("../../..")
}

fn worker() -> WorkerCommand {
    let dir = repo().join("workers/document-worker");
    let python = dir.join(if cfg!(windows) {
        ".venv/Scripts/python.exe"
    } else {
        ".venv/bin/python"
    });
    assert!(python.exists(), "run `uv sync` in workers/document-worker");
    WorkerCommand {
        program: python,
        args: vec!["-m".into(), "methodgraph_worker".into()],
        cwd: Some(dir),
        env: Default::default(),
    }
}

#[test]
fn importing_the_hyre_pdf_yields_the_fixture_outline() {
    let tmp = tempfile::tempdir().unwrap();
    let mut library = Library::open(tmp.path()).unwrap();
    let project = library
        .create(
            "HyRe",
            &repo().join("fixtures/papers/hyre-sample/paper.pdf"),
        )
        .unwrap();
    assert_eq!(project.status.as_str(), "parsing");

    let (tx, rx) = channel();
    let tx = Mutex::new(tx);
    let jobs = Supervisor::new(
        worker(),
        tmp.path().join("logs/worker.log"),
        Arc::new(move |e: &WorkerEvent| tx.lock().unwrap().send(e.clone()).unwrap()),
    );
    let (params, log) = library.parse_request(&project.id, Parser::Pymupdf).unwrap();
    let key = format!("parse:{}", project.id);
    let job = jobs.submit_unique(&key, "parse_document", params.clone(), Some(log.clone()));
    assert_eq!(
        jobs.submit_unique(&key, "parse_document", params, Some(log)),
        job,
        "one parse per project"
    );

    let mut progress = 0;
    let result = loop {
        let e = rx.recv_timeout(Duration::from_secs(60)).expect("job event");
        match e {
            WorkerEvent::Progress { .. } => progress += 1,
            WorkerEvent::Result { result, .. } => break result,
            WorkerEvent::Error { message, .. } => panic!("parse failed: {message}"),
        }
    };
    assert_eq!(progress, 2, "one progress event per page");
    assert_eq!(result["warnings"], 1, "the fallback_parser warning");

    let opened = library.open_project(&project.id).unwrap();
    assert_eq!(opened.project.status.as_str(), "ready");
    assert!(
        opened
            .project
            .paper_title
            .as_deref()
            .unwrap()
            .starts_with("HyRe:")
    );
    assert_eq!(opened.project.authors, ["Ada Example", "Ben Sample"]);
    let document = opened.document.expect("document written");
    assert_eq!(
        document.document_id,
        format!("doc_{}", project.id.trim_start_matches("p_"))
    );

    let outline = |sections: &Value| -> Vec<(String, String, Value, i64, Value, String)> {
        sections
            .as_array()
            .unwrap()
            .iter()
            .map(|s| {
                (
                    s["id"].as_str().unwrap().into(),
                    s["heading"].as_str().unwrap().into(),
                    s["number"].clone(),
                    s["level"].as_i64().unwrap(),
                    s["parent_id"].clone(),
                    s["role"].as_str().unwrap().into(),
                )
            })
            .collect()
    };
    let fixture: Value = serde_json::from_str(
        &std::fs::read_to_string(
            repo().join("fixtures/papers/hyre-sample/normalized-document.json"),
        )
        .unwrap(),
    )
    .unwrap();
    let parsed = serde_json::to_value(&document).unwrap();
    assert_eq!(outline(&parsed["sections"]), outline(&fixture["sections"]));

    // With a document and a graph, re-parsing would orphan the graph's evidence.
    library.create_empty_graph(&project.id).unwrap();
    assert!(matches!(
        library.parse_request(&project.id, Parser::Docling),
        Err(LibraryError::HasGraph(_))
    ));
    jobs.shutdown(Duration::from_secs(2));
}
