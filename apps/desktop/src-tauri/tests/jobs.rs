//! P2-02 acceptance: spawn the real Python worker, run `health`, kill the worker mid-job, see
//! the job fail and the worker restart on the next request. Needs the worker's venv:
//! `uv sync` in workers/document-worker (CI does this).

use std::path::{Path, PathBuf};
use std::sync::mpsc::{Receiver, channel};
use std::sync::{Arc, Mutex};
use std::time::Duration;

use methodgraph_lib::jobs::{JobStatus, Supervisor};
use methodgraph_lib::worker::{ErrorCode, WorkerCommand, WorkerEvent};
use serde_json::json;

fn worker_dir() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR")).join("../../../workers/document-worker")
}

/// The venv's python directly (faster than `uv run`), with the test-only slow job enabled.
fn command(script: Option<&str>) -> WorkerCommand {
    let python = worker_dir().join(if cfg!(windows) {
        ".venv/Scripts/python.exe"
    } else {
        ".venv/bin/python"
    });
    assert!(
        python.exists(),
        "{} missing: run `uv sync` in workers/document-worker",
        python.display()
    );
    let args = match script {
        Some(code) => vec!["-c".into(), code.into()],
        None => vec!["-m".into(), "methodgraph_worker".into()],
    };
    WorkerCommand {
        program: python,
        args,
        cwd: Some(worker_dir()),
        env: [("METHODGRAPH_WORKER_TEST_JOBS".to_string(), "1".to_string())].into(),
    }
}

struct Harness {
    sup: Supervisor,
    rx: Receiver<WorkerEvent>,
    _tmp: tempfile::TempDir,
    app_log: PathBuf,
    all: Arc<Mutex<Vec<WorkerEvent>>>,
}

fn harness(script: Option<&str>) -> Harness {
    let tmp = tempfile::tempdir().unwrap();
    let app_log = tmp.path().join("logs/worker.log");
    let (tx, rx) = channel();
    let tx = Mutex::new(tx);
    let all = Arc::new(Mutex::new(Vec::new()));
    let seen = all.clone();
    let sup = Supervisor::new(
        command(script),
        app_log.clone(),
        Arc::new(move |e: &WorkerEvent| {
            seen.lock().unwrap().push(e.clone());
            tx.lock().unwrap().send(e.clone()).unwrap();
        }),
    );
    Harness {
        sup,
        rx,
        _tmp: tmp,
        app_log,
        all,
    }
}

impl Harness {
    fn terminal(&self, id: &str) -> WorkerEvent {
        loop {
            let e = self
                .rx
                .recv_timeout(Duration::from_secs(30))
                .expect("event");
            if e.id() == id && e.is_terminal() {
                return e;
            }
        }
    }

    fn progress(&self, id: &str) {
        loop {
            let e = self
                .rx
                .recv_timeout(Duration::from_secs(30))
                .expect("event");
            if e.id() == id && !e.is_terminal() {
                return;
            }
        }
    }
}

impl Drop for Harness {
    fn drop(&mut self) {
        self.sup.shutdown(Duration::from_secs(2));
    }
}

/// Every event the UI received is valid per the protocol JSON schema.
fn assert_schema_valid(events: &[WorkerEvent]) {
    let schema: serde_json::Value = serde_json::from_str(
        &std::fs::read_to_string(
            Path::new(env!("CARGO_MANIFEST_DIR"))
                .join("../../../schemas/worker-protocol.schema.json"),
        )
        .unwrap(),
    )
    .unwrap();
    let validator = jsonschema::validator_for(&schema).unwrap();
    for e in events {
        let v = serde_json::to_value(e).unwrap();
        assert!(validator.is_valid(&v), "{v}");
    }
}

#[cfg(unix)]
fn kill9(pid: u32) {
    let ok = std::process::Command::new("kill")
        .args(["-9", &pid.to_string()])
        .status()
        .unwrap()
        .success();
    assert!(ok);
}

#[cfg(unix)]
#[test]
fn health_then_crash_mid_job_then_restart() {
    let h = harness(None);

    let id = h.sup.submit("health", json!({}), None);
    match h.terminal(&id) {
        WorkerEvent::Result { result, .. } => assert!(result.contains_key("version")),
        other => panic!("{other:?}"),
    }
    let first_pid = h.sup.worker_pid().unwrap();

    // A slow job, killed after its first progress event; a second job waits in the queue.
    let slow = h.sup.submit("parse_document", json!({"ticks": 200}), None);
    let queued = h.sup.submit("parse_document", json!({"ticks": 2}), None);
    h.progress(&slow);
    assert_eq!(h.sup.status(&queued), Some(JobStatus::Queued));
    kill9(first_pid);

    match h.terminal(&slow) {
        WorkerEvent::Error { code, message, .. } => {
            assert_eq!(code, ErrorCode::Internal);
            assert!(message.contains("exited unexpectedly"), "{message}");
        }
        other => panic!("{other:?}"),
    }
    assert_eq!(h.sup.status(&slow), Some(JobStatus::Failed));

    // The queued job runs on a fresh worker, and so does the next request.
    assert!(matches!(h.terminal(&queued), WorkerEvent::Result { .. }));
    let id = h.sup.submit("health", json!({}), None);
    assert!(matches!(h.terminal(&id), WorkerEvent::Result { .. }));
    let new_pid = h.sup.worker_pid().unwrap();
    assert_ne!(new_pid, first_pid, "restarted");

    assert_schema_valid(&h.all.lock().unwrap());
}

#[test]
fn cancel_running_and_queued_jobs() {
    let h = harness(None);
    let running = h.sup.submit("parse_document", json!({"ticks": 200}), None);
    let queued = h.sup.submit("parse_document", json!({"ticks": 200}), None);
    h.progress(&running);

    assert!(h.sup.cancel(&queued));
    assert!(matches!(
        h.terminal(&queued),
        WorkerEvent::Error {
            code: ErrorCode::Cancelled,
            ..
        }
    ));
    assert!(h.sup.cancel(&running));
    assert!(matches!(
        h.terminal(&running),
        WorkerEvent::Error {
            code: ErrorCode::Cancelled,
            ..
        }
    ));
    assert_eq!(h.sup.status(&running), Some(JobStatus::Cancelled));
    assert_eq!(h.sup.status(&queued), Some(JobStatus::Cancelled));
    assert!(!h.sup.cancel(&running), "already finished");
    assert!(!h.sup.cancel("job_nope"));
    assert_schema_valid(&h.all.lock().unwrap());
}

#[test]
fn worker_errors_pass_through() {
    let h = harness(None);
    let id = h.sup.submit("extract_graph", json!({}), None);
    match h.terminal(&id) {
        WorkerEvent::Error { code, .. } => assert_eq!(code, ErrorCode::BadRequest),
        other => panic!("{other:?}"),
    }
    assert_eq!(h.sup.status(&id), Some(JobStatus::Failed));
}

#[test]
fn invalid_message_fails_the_job_and_restarts() {
    // A fake worker that answers every request with garbage, and logs to stderr.
    let script = "import sys\nfor line in sys.stdin:\n    print('oops', file=sys.stderr, flush=True)\n    print('{\"kind\":\"weird\"}', flush=True)\n";
    let h = harness(Some(script));
    let a = h.sup.submit("health", json!({}), None);
    match h.terminal(&a) {
        WorkerEvent::Error { code, message, .. } => {
            assert_eq!(code, ErrorCode::Internal);
            assert!(message.contains("invalid message"), "{message}");
        }
        other => panic!("{other:?}"),
    }
    let pid = h.sup.worker_pid();
    assert!(pid.is_none(), "the bad worker was killed");
    let b = h.sup.submit("health", json!({}), None);
    assert!(
        matches!(h.terminal(&b), WorkerEvent::Error { .. }),
        "a new worker was started for it"
    );
    std::thread::sleep(Duration::from_millis(200));
    let log = std::fs::read_to_string(&h.app_log).unwrap();
    assert!(log.contains("oops"), "stderr captured: {log}");
}

#[test]
fn a_worker_that_cannot_start_fails_the_job() {
    let tmp = tempfile::tempdir().unwrap();
    let (tx, rx) = channel();
    let tx = Mutex::new(tx);
    let mut cmd = command(None);
    cmd.program = tmp.path().join("no-such-python");
    let sup = Supervisor::new(
        cmd,
        tmp.path().join("w.log"),
        Arc::new(move |e: &WorkerEvent| tx.lock().unwrap().send(e.clone()).unwrap()),
    );
    let id = sup.submit("health", json!({}), None);
    let e = rx.recv_timeout(Duration::from_secs(5)).unwrap();
    assert_eq!(e.id(), id);
    assert!(matches!(e, WorkerEvent::Error { .. }));
    assert_eq!(sup.status(&id), Some(JobStatus::Failed));
}

#[test]
fn stderr_goes_to_the_running_jobs_log() {
    let script = "import sys, json\nfor line in sys.stdin:\n    r = json.loads(line)\n    print('working on ' + r['id'], file=sys.stderr, flush=True)\n    import time; time.sleep(0.2)\n    print(json.dumps({'kind':'result','id':r['id'],'result':{}}), flush=True)\n";
    let h = harness(Some(script));
    let project_log = h._tmp.path().join("project/logs/worker.log");
    let id = h.sup.submit("health", json!({}), Some(project_log.clone()));
    assert!(matches!(h.terminal(&id), WorkerEvent::Result { .. }));
    assert!(
        std::fs::read_to_string(project_log)
            .unwrap()
            .contains(&format!("working on {id}"))
    );
}
