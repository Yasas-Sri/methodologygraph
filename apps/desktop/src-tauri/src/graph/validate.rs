//! Semantic validation (V-codes = errors, W-codes = warnings), docs/graph-schema.md §6.
//!
//! This mirrors the reference implementation `scripts/check_fixtures.py::semantic_check`
//! rule for rule. Both are tested against `tests/fixtures/invalid/`; change them together.
//! Schema-level checks happen at deserialization, so `validate` assumes a schema-valid graph.

use std::collections::{HashMap, HashSet};

use serde::Serialize;

use crate::document::Document;
use crate::graph::types::{EdgeType, EvidenceKind, Graph, Provenance, ReproStatus, Verification};

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct Issue {
    pub code: &'static str,
    pub message: String,
    pub item_id: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Eq, Default, Serialize)]
pub struct Report {
    pub errors: Vec<Issue>,
    pub warnings: Vec<Issue>,
}

impl Report {
    fn error(&mut self, code: &'static str, item_id: Option<&str>, message: String) {
        self.errors.push(Issue {
            code,
            message,
            item_id: item_id.map(str::to_owned),
        });
    }

    fn warn(&mut self, code: &'static str, item_id: Option<&str>, message: String) {
        self.warnings.push(Issue {
            code,
            message,
            item_id: item_id.map(str::to_owned),
        });
    }
}

/// Collapse runs of whitespace, like Python's `" ".join(s.split())`.
fn normalize_ws(s: &str) -> String {
    s.split_whitespace().collect::<Vec<_>>().join(" ")
}

/// Python-style `text[start:end]` over code points, clamped to the text.
fn char_slice(text: &str, start: u64, end: Option<u64>) -> String {
    let start = usize::try_from(start).unwrap_or(usize::MAX);
    let chars = text.chars().skip(start);
    match end {
        Some(end) => {
            let end = usize::try_from(end).unwrap_or(usize::MAX);
            chars.take(end.saturating_sub(start)).collect()
        }
        None => chars.collect(),
    }
}

/// Every id in `ids` repeated after its first occurrence reports `code`.
fn check_unique<'a>(
    report: &mut Report,
    ids: impl Iterator<Item = &'a str>,
    label: &str,
    code: &'static str,
) -> HashSet<&'a str> {
    let mut seen = HashSet::new();
    for id in ids {
        if !seen.insert(id) {
            report.error(code, Some(id), format!("duplicate {label} id '{id}'"));
        }
    }
    seen
}

pub fn validate(g: &Graph, doc: Option<&Document>) -> Report {
    let mut r = Report::default();

    let node_ids = check_unique(
        &mut r,
        g.nodes.iter().map(|n| n.id.as_str()),
        "node",
        "V001",
    );
    check_unique(
        &mut r,
        g.edges.iter().map(|e| e.id.as_str()),
        "edge",
        "V002",
    );
    let ev_ids = check_unique(
        &mut r,
        g.evidence.iter().map(|e| e.id.as_str()),
        "evidence",
        "V003",
    );
    // Later duplicates win, as in the reference's dict comprehensions.
    let ev_by_id: HashMap<&str, _> = g.evidence.iter().map(|e| (e.id.as_str(), e)).collect();
    let nodes: HashMap<&str, _> = g.nodes.iter().map(|n| (n.id.as_str(), n)).collect();

    // V004, V005: edge endpoints
    for e in &g.edges {
        for (end, id) in [("source", &e.source), ("target", &e.target)] {
            if !node_ids.contains(id.as_str()) {
                r.error(
                    "V004",
                    Some(&e.id),
                    format!("edge '{}' {end} '{id}' is not a node", e.id),
                );
            }
        }
        if e.source == e.target {
            r.error(
                "V005",
                Some(&e.id),
                format!("edge '{}' is a self-loop", e.id),
            );
        }
    }

    // V006: parent exists and isn't the node itself
    for n in &g.nodes {
        if let Some(p) = &n.parent_id
            && (!node_ids.contains(p.as_str()) || *p == n.id)
        {
            r.error(
                "V006",
                Some(&n.id),
                format!("node '{}' has invalid parent_id '{p}'", n.id),
            );
        }
    }

    // V007: no cycles in the parent hierarchy
    for n in &g.nodes {
        let mut seen = HashSet::new();
        let mut cur = Some(n.id.as_str());
        while let Some(id) = cur {
            let Some(node) = nodes.get(id) else { break };
            if !seen.insert(id) {
                r.error(
                    "V007",
                    Some(&n.id),
                    format!("parent cycle through '{}'", n.id),
                );
                break;
            }
            cur = node.parent_id.as_deref();
        }
    }

    // V008: referenced evidence exists
    let check_refs = |r: &mut Report, item: &str, owner: &str, ids: &[String]| {
        for i in ids {
            if !ev_ids.contains(i.as_str()) {
                r.error(
                    "V008",
                    Some(item),
                    format!("{owner} references missing evidence '{i}'"),
                );
            }
        }
    };

    for n in &g.nodes {
        let owner = format!("node '{}'", n.id);
        check_refs(&mut r, &n.id, &owner, &n.evidence_ids);
        for a in &n.attributes {
            check_refs(
                &mut r,
                &n.id,
                &format!("{owner} attribute '{}'", a.key),
                &a.evidence_ids,
            );
            if a.provenance == Provenance::Explicit && a.evidence_ids.is_empty() {
                r.error(
                    "V009",
                    Some(&n.id),
                    format!(
                        "explicit attribute '{}' on '{}' has no evidence",
                        a.key, n.id
                    ),
                );
            }
        }
        for s in &n.notation {
            check_refs(
                &mut r,
                &n.id,
                &format!("{owner} notation '{}'", s.symbol),
                &s.evidence_ids,
            );
        }
        // V010: reused_from only with contribution = reused
        if n.reused_from.as_deref().is_some_and(|s| !s.is_empty())
            && n.contribution != crate::graph::types::Contribution::Reused
        {
            r.error(
                "V010",
                Some(&n.id),
                format!(
                    "node '{}' has reused_from but contribution is not 'reused'",
                    n.id
                ),
            );
        }
    }
    for e in &g.edges {
        check_refs(&mut r, &e.id, &format!("edge '{}'", e.id), &e.evidence_ids);
    }

    // V009: explicit nodes and edges need verified evidence; W002: inferred without evidence
    let verified = |ids: &[String]| {
        ids.iter().any(|i| {
            ev_by_id.get(i.as_str()).is_some_and(|ev| {
                matches!(
                    ev.verification,
                    Verification::Exact | Verification::Fuzzy | Verification::Manual
                )
            })
        })
    };
    let items = g
        .nodes
        .iter()
        .map(|n| {
            (
                "node",
                n.id.as_str(),
                n.provenance,
                n.evidence_ids.as_slice(),
            )
        })
        .chain(g.edges.iter().map(|e| {
            (
                "edge",
                e.id.as_str(),
                e.provenance,
                e.evidence_ids.as_slice(),
            )
        }));
    for (label, id, provenance, evidence_ids) in items {
        if provenance == Provenance::Explicit && !verified(evidence_ids) {
            r.error(
                "V009",
                Some(id),
                format!("explicit {label} '{id}' has no verified evidence"),
            );
        }
        if provenance == Provenance::Inferred && evidence_ids.is_empty() {
            r.warn(
                "W002",
                Some(id),
                format!("inferred {label} '{id}' has no supporting evidence"),
            );
        }
    }

    // V011, V015: reproducibility checklist
    for item in &g.reproducibility {
        let key = serde_json::to_value(item.key)
            .ok()
            .and_then(|v| v.as_str().map(str::to_owned))
            .unwrap_or_default();
        match item.status {
            ReproStatus::NotFound if item.value.is_some() || !item.evidence_ids.is_empty() => {
                r.error(
                    "V011",
                    Some(&key),
                    format!("repro '{key}' is not_found but has value/evidence"),
                );
            }
            ReproStatus::Found | ReproStatus::Partial
                if item.value.is_none() || item.evidence_ids.is_empty() =>
            {
                r.error(
                    "V011",
                    Some(&key),
                    format!("repro '{key}' is found/partial but lacks value or evidence"),
                );
            }
            _ => {}
        }
        check_refs(&mut r, &key, &format!("repro '{key}'"), &item.evidence_ids);
        for nid in &item.node_ids {
            if !node_ids.contains(nid.as_str()) {
                r.error(
                    "V015",
                    Some(&key),
                    format!("repro '{key}' references missing node '{nid}'"),
                );
            }
        }
    }

    // V012, V013: evidence offsets and block ids
    for ev in &g.evidence {
        if let (Some(start), Some(end)) = (ev.char_start, ev.char_end)
            && end < start
        {
            r.error(
                "V012",
                Some(&ev.id),
                format!("evidence '{}' has char_end < char_start", ev.id),
            );
        }
        if ev.kind != EvidenceKind::Manual && ev.block_id.is_none() {
            r.error(
                "V013",
                Some(&ev.id),
                format!("evidence '{}' needs a block_id", ev.id),
            );
        }
    }

    // V013, V014, V016: checks against the normalized document
    if let Some(doc) = doc {
        if g.paper.document_id != doc.document_id {
            r.error(
                "V014",
                None,
                "graph.paper.document_id does not match document".into(),
            );
        }
        if g.paper.source_sha256 != doc.source.sha256 {
            r.error(
                "V014",
                None,
                "graph.paper.source_sha256 does not match document source".into(),
            );
        }
        let blocks: HashMap<&str, _> = doc.blocks.iter().map(|b| (b.id.as_str(), b)).collect();
        for ev in &g.evidence {
            let Some(block_id) = ev.block_id.as_deref() else {
                continue;
            };
            match blocks.get(block_id) {
                None => r.error(
                    "V013",
                    Some(&ev.id),
                    format!("evidence '{}' block '{block_id}' not in document", ev.id),
                ),
                Some(block) => {
                    if let Some(start) = ev.char_start
                        && ev.verification == Verification::Exact
                        && normalize_ws(&char_slice(&block.text, start, ev.char_end))
                            != normalize_ws(&ev.quote)
                    {
                        r.error(
                            "V016",
                            Some(&ev.id),
                            format!("evidence '{}' offsets do not select the quote", ev.id),
                        );
                    }
                }
            }
        }
    }

    // W006: layout positions for unknown nodes
    if let Some(layout) = &g.layout {
        for id in layout.positions.keys() {
            if !node_ids.contains(id.as_str()) {
                r.warn(
                    "W006",
                    Some(id),
                    format!("layout position for unknown node '{id}'"),
                );
            }
        }
    }

    // W001: isolated nodes
    let mut degree: HashMap<&str, usize> = HashMap::new();
    for e in &g.edges {
        *degree.entry(e.source.as_str()).or_default() += 1;
        *degree.entry(e.target.as_str()).or_default() += 1;
    }
    let has_children: HashSet<&str> = g
        .nodes
        .iter()
        .filter_map(|n| n.parent_id.as_deref())
        .collect();
    for n in &g.nodes {
        if !degree.contains_key(n.id.as_str()) && !has_children.contains(n.id.as_str()) {
            r.warn(
                "W001",
                Some(&n.id),
                format!("node '{}' is isolated (no edges, no children)", n.id),
            );
        }
    }

    // W003: data_flow cycle
    let mut adj: HashMap<&str, Vec<&str>> = HashMap::new();
    for e in g.edges.iter().filter(|e| e.edge_type == EdgeType::DataFlow) {
        adj.entry(e.source.as_str())
            .or_default()
            .push(e.target.as_str());
    }
    if has_cycle(&adj) {
        r.warn(
            "W003",
            None,
            "data_flow edges contain a cycle (may be legitimate, e.g. iterative refinement)".into(),
        );
    }

    // W004: possible duplicates (same type, same trimmed lowercase name)
    let mut names: HashMap<(_, String), Vec<&str>> = HashMap::new();
    for n in &g.nodes {
        names
            .entry((n.node_type, n.name.trim().to_lowercase()))
            .or_default()
            .push(&n.id);
    }
    let mut dupes: Vec<_> = names.into_iter().filter(|(_, ids)| ids.len() > 1).collect();
    dupes.sort_by(|a, b| a.1.cmp(&b.1));
    for ((_, name), ids) in dupes {
        r.warn(
            "W004",
            ids.first().copied(),
            format!("possible duplicate '{name}': {ids:?}"),
        );
    }

    // W005: edge between a node and its own parent
    for e in &g.edges {
        if let (Some(s), Some(t)) = (nodes.get(e.source.as_str()), nodes.get(e.target.as_str()))
            && (s.parent_id.as_deref() == Some(&t.id) || t.parent_id.as_deref() == Some(&s.id))
        {
            r.warn(
                "W005",
                Some(&e.id),
                format!(
                    "edge '{}' connects a node to its own parent; use parent_id for containment",
                    e.id
                ),
            );
        }
    }

    r
}

/// Depth-first search for a cycle in a directed graph.
fn has_cycle(adj: &HashMap<&str, Vec<&str>>) -> bool {
    #[derive(Clone, Copy, PartialEq)]
    enum State {
        Visiting,
        Done,
    }
    fn visit<'a>(
        u: &'a str,
        adj: &HashMap<&'a str, Vec<&'a str>>,
        state: &mut HashMap<&'a str, State>,
    ) -> bool {
        state.insert(u, State::Visiting);
        for &v in adj.get(u).map(Vec::as_slice).unwrap_or_default() {
            match state.get(v).copied() {
                Some(State::Visiting) => return true,
                None if visit(v, adj, state) => return true,
                _ => {}
            }
        }
        state.insert(u, State::Done);
        false
    }
    let mut state = HashMap::new();
    let mut starts: Vec<&str> = adj.keys().copied().collect();
    starts.sort_unstable();
    starts
        .into_iter()
        .any(|u| !state.contains_key(u) && visit(u, adj, &mut state))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn char_slice_matches_python_slicing() {
        assert_eq!(char_slice("héllo", 1, Some(3)), "él");
        assert_eq!(char_slice("abc", 1, None), "bc");
        assert_eq!(char_slice("abc", 2, Some(99)), "c");
        assert_eq!(char_slice("abc", 5, Some(1)), "");
    }

    #[test]
    fn normalize_ws_collapses_runs() {
        assert_eq!(normalize_ws("  a \n\t b  "), "a b");
    }

    #[test]
    fn detects_cycles() {
        let acyclic = HashMap::from([("a", vec!["b"]), ("b", vec!["c"])]);
        assert!(!has_cycle(&acyclic));
        let cyclic = HashMap::from([("a", vec!["b"]), ("b", vec!["a"])]);
        assert!(has_cycle(&cyclic));
    }
}
