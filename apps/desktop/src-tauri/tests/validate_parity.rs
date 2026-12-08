//! Parity with the reference validator (scripts/check_fixtures.py): every fixture in
//! tests/fixtures/invalid/<CODE>.graph.json must make the Rust validator report <CODE>.

use std::fs;
use std::path::{Path, PathBuf};

use methodgraph_lib::document::Document;
use methodgraph_lib::graph::types::Graph;
use methodgraph_lib::graph::validate::{Report, validate};
use serde::de::DeserializeOwned;

fn repo_root() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR")).join("../../..")
}

fn load<T: DeserializeOwned>(path: &Path) -> T {
    let text = fs::read_to_string(path).unwrap_or_else(|e| panic!("{}: {e}", path.display()));
    serde_json::from_str(&text).unwrap_or_else(|e| panic!("{}: {e}", path.display()))
}

fn hyre_document() -> Document {
    load(&repo_root().join("fixtures/papers/hyre-sample/normalized-document.json"))
}

fn codes(issues: &[methodgraph_lib::graph::validate::Issue]) -> Vec<&'static str> {
    issues.iter().map(|i| i.code).collect()
}

#[test]
fn hyre_fixture_is_clean() {
    let graph: Graph = load(&repo_root().join("fixtures/expected-graphs/hyre-sample.graph.json"));
    let report = validate(&graph, Some(&hyre_document()));
    assert_eq!(report, Report::default(), "{report:#?}");
}

#[test]
fn every_rule_has_a_fixture_and_is_reported() {
    let doc = hyre_document();
    let mut paths: Vec<PathBuf> = fs::read_dir(repo_root().join("tests/fixtures/invalid"))
        .expect("invalid fixtures dir")
        .map(|e| e.expect("dir entry").path())
        .filter(|p| p.to_string_lossy().ends_with(".graph.json"))
        .collect();
    paths.sort();

    let mut seen = Vec::new();
    for path in &paths {
        let name = path
            .file_name()
            .and_then(|n| n.to_str())
            .expect("utf-8 name");
        let code = &name[..4];
        let report = validate(&load(path), Some(&doc));
        if code.starts_with('W') {
            assert!(
                report.errors.is_empty(),
                "{code}: unexpected errors {report:#?}"
            );
            assert!(
                codes(&report.warnings).contains(&code),
                "{code}: {report:#?}"
            );
        } else {
            assert!(codes(&report.errors).contains(&code), "{code}: {report:#?}");
        }
        seen.push(code.to_string());
    }

    let expected: Vec<String> = (1..=16)
        .map(|i| format!("V{i:03}"))
        .chain((1..=6).map(|i| format!("W{i:03}")))
        .collect();
    assert_eq!(seen, expected);
}
