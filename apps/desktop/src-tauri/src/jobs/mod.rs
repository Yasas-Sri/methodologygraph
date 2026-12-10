//! Job queue over the worker (architecture.md §4). Jobs run one at a time, in order; only the
//! running job is ever sent to the worker, so a crash fails that job alone and the queue
//! continues on a fresh worker. The worker is started on the first job, and again after it
//! dies on the next job. Every message from it is validated; an invalid one fails the job,
//! is logged, and restarts the worker.

use std::collections::{HashMap, VecDeque};
use std::fs::OpenOptions;
use std::io::Write;
use std::path::PathBuf;
use std::process::Child;
use std::sync::{Arc, Mutex, MutexGuard};
use std::thread;
use std::time::{Duration, Instant};

use serde::Serialize;
use serde_json::Value;

use crate::worker::{self, ErrorCode, WorkerCommand, WorkerEvent};

pub type JobId = String;
pub type EventSink = Arc<dyn Fn(&WorkerEvent) + Send + Sync>;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum JobStatus {
    Queued,
    Running,
    Succeeded,
    Failed,
    Cancelled,
}

struct Job {
    id: JobId,
    method: String,
    params: Value,
    /// stderr while this job runs goes here (`<project>/logs/worker.log`).
    log: Option<PathBuf>,
}

struct Running {
    child: Child,
    stdin: std::process::ChildStdin,
}

#[derive(Default)]
struct State {
    worker: Option<Running>,
    generation: u64,
    queue: VecDeque<Job>,
    current: Option<Job>,
    statuses: HashMap<JobId, JobStatus>,
    /// Active job per key (`submit_unique`).
    keys: HashMap<String, JobId>,
    next_id: u64,
}

struct Inner {
    cmd: WorkerCommand,
    sink: EventSink,
    /// stderr when no job runs.
    app_log: PathBuf,
    state: Mutex<State>,
}

#[derive(Clone)]
pub struct Supervisor {
    inner: Arc<Inner>,
}

impl Supervisor {
    pub fn new(cmd: WorkerCommand, app_log: PathBuf, sink: EventSink) -> Self {
        Self {
            inner: Arc::new(Inner {
                cmd,
                sink,
                app_log,
                state: Mutex::new(State::default()),
            }),
        }
    }

    fn lock(&self) -> MutexGuard<'_, State> {
        // A panic while holding the lock leaves consistent-enough state for a job queue.
        self.inner.state.lock().unwrap_or_else(|p| p.into_inner())
    }

    /// Queue a request (`health`, `parse_document`, `extract_graph`); returns its job id.
    pub fn submit(&self, method: &str, params: Value, log: Option<PathBuf>) -> JobId {
        self.submit_inner(None, method, params, log)
    }

    /// Like `submit`, but while a job with the same key is queued or running, return that job
    /// instead of starting another (one parse per project).
    pub fn submit_unique(
        &self,
        key: &str,
        method: &str,
        params: Value,
        log: Option<PathBuf>,
    ) -> JobId {
        self.submit_inner(Some(key), method, params, log)
    }

    fn submit_inner(
        &self,
        key: Option<&str>,
        method: &str,
        params: Value,
        log: Option<PathBuf>,
    ) -> JobId {
        let mut events = Vec::new();
        let id = {
            let mut s = self.lock();
            if let Some(existing) = key.and_then(|k| s.keys.get(k))
                && matches!(
                    s.statuses.get(existing),
                    Some(JobStatus::Queued | JobStatus::Running)
                )
            {
                return existing.clone();
            }
            s.next_id += 1;
            let id = format!("job_{}", s.next_id);
            if let Some(k) = key {
                s.keys.insert(k.to_string(), id.clone());
            }
            s.statuses.insert(id.clone(), JobStatus::Queued);
            s.queue.push_back(Job {
                id: id.clone(),
                method: method.into(),
                params,
                log,
            });
            self.dispatch(&mut s, &mut events);
            id
        };
        self.emit(events);
        id
    }

    pub fn status(&self, id: &str) -> Option<JobStatus> {
        self.lock().statuses.get(id).copied()
    }

    /// Cancel a job: a queued one ends now, a running one at the worker's next check.
    /// Returns false for unknown or finished jobs.
    pub fn cancel(&self, id: &str) -> bool {
        let mut events = Vec::new();
        let found = {
            let mut s = self.lock();
            if let Some(pos) = s.queue.iter().position(|j| j.id == id) {
                s.queue.remove(pos);
                s.statuses.insert(id.into(), JobStatus::Cancelled);
                events.push(WorkerEvent::error(
                    id,
                    ErrorCode::Cancelled,
                    "Cancelled.",
                    true,
                ));
                true
            } else if s.current.as_ref().is_some_and(|j| j.id == id) {
                let line = worker::request_line(
                    &format!("cancel_{id}"),
                    "cancel",
                    &serde_json::json!({"target_id": id}),
                );
                if let Some(w) = s.worker.as_mut()
                    && worker::write_line(&mut w.stdin, &line).is_err()
                {
                    self.worker_died(&mut s, "the worker stopped accepting requests", &mut events);
                }
                true
            } else {
                false
            }
        };
        self.emit(events);
        found
    }

    /// Process id of the current worker, if one runs.
    pub fn worker_pid(&self) -> Option<u32> {
        self.lock().worker.as_ref().map(|w| w.child.id())
    }

    /// Ask the worker to exit (app shutdown); kill it if it hasn't after `grace`.
    pub fn shutdown(&self, grace: Duration) {
        let worker = {
            let mut s = self.lock();
            s.queue.clear();
            s.generation += 1; // the reader of the old worker ignores what comes next
            s.worker.take()
        };
        if let Some(mut w) = worker {
            let _ = worker::write_line(
                &mut w.stdin,
                &worker::request_line("shutdown", "shutdown", &serde_json::json!({})),
            );
            let deadline = Instant::now() + grace;
            while Instant::now() < deadline {
                if let Ok(Some(_)) = w.child.try_wait() {
                    return;
                }
                thread::sleep(Duration::from_millis(20));
            }
            let _ = w.child.kill();
            let _ = w.child.wait();
        }
    }

    fn emit(&self, events: Vec<WorkerEvent>) {
        for e in &events {
            (self.inner.sink)(e);
        }
    }

    /// Start the next queued job if none runs, spawning a worker if needed.
    fn dispatch(&self, s: &mut State, events: &mut Vec<WorkerEvent>) {
        while s.current.is_none() {
            let Some(job) = s.queue.pop_front() else {
                return;
            };
            if s.worker.is_none()
                && let Err(e) = self.start_worker(s)
            {
                tracing::error!("could not start the worker: {e}");
                s.statuses.insert(job.id.clone(), JobStatus::Failed);
                events.push(WorkerEvent::error(
                    &job.id,
                    ErrorCode::Internal,
                    format!("Could not start the worker: {e}"),
                    true,
                ));
                continue;
            }
            let line = worker::request_line(&job.id, &job.method, &job.params);
            s.statuses.insert(job.id.clone(), JobStatus::Running);
            s.current = Some(job);
            if let Some(w) = s.worker.as_mut()
                && worker::write_line(&mut w.stdin, &line).is_err()
            {
                self.worker_died(s, "the worker stopped accepting requests", events);
            }
        }
    }

    fn start_worker(&self, s: &mut State) -> std::io::Result<()> {
        let spawned = worker::spawn(&self.inner.cmd)?;
        s.generation += 1;
        let generation = s.generation;
        s.worker = Some(Running {
            child: spawned.child,
            stdin: spawned.stdin,
        });

        let sup = self.clone();
        thread::spawn(move || {
            for line in worker::lines(spawned.stdout) {
                sup.on_line(generation, &line);
            }
            sup.on_exit(generation);
        });
        let sup = self.clone();
        thread::spawn(move || {
            for line in worker::lines(spawned.stderr) {
                sup.log_stderr(&line);
            }
        });
        Ok(())
    }

    fn on_line(&self, generation: u64, line: &str) {
        let mut events = Vec::new();
        {
            let mut s = self.lock();
            if s.generation != generation {
                return; // from a worker we already gave up on
            }
            match WorkerEvent::parse(line) {
                Ok(event) => {
                    let current = s.current.as_ref().map(|j| j.id.clone());
                    if current.as_deref() == Some(event.id()) {
                        if event.is_terminal() {
                            let status = match &event {
                                WorkerEvent::Result { .. } => JobStatus::Succeeded,
                                WorkerEvent::Error {
                                    code: ErrorCode::Cancelled,
                                    ..
                                } => JobStatus::Cancelled,
                                _ => JobStatus::Failed,
                            };
                            s.statuses.insert(event.id().into(), status);
                            s.current = None;
                        }
                        events.push(event);
                        self.dispatch(&mut s, &mut events);
                    } else if !event.id().starts_with("cancel_") {
                        tracing::warn!("worker event for unknown request {}", event.id());
                    }
                }
                Err(e) => {
                    tracing::error!("invalid worker message ({e}): {line}");
                    self.kill_worker(&mut s);
                    self.worker_died(
                        &mut s,
                        &format!("the worker sent an invalid message ({e})"),
                        &mut events,
                    );
                }
            }
        }
        self.emit(events);
    }

    fn on_exit(&self, generation: u64) {
        let mut events = Vec::new();
        {
            let mut s = self.lock();
            if s.generation != generation {
                return;
            }
            let status = s
                .worker
                .as_mut()
                .and_then(|w| w.child.wait().ok())
                .map(|st| st.to_string())
                .unwrap_or_else(|| "unknown status".into());
            tracing::warn!("worker exited ({status})");
            self.worker_died(
                &mut s,
                &format!("the worker exited unexpectedly ({status})"),
                &mut events,
            );
        }
        self.emit(events);
    }

    fn kill_worker(&self, s: &mut State) {
        if let Some(mut w) = s.worker.take() {
            let _ = w.child.kill();
            let _ = w.child.wait();
        }
    }

    /// Forget the worker, fail the running job, and carry on with the queue (which restarts it).
    fn worker_died(&self, s: &mut State, why: &str, events: &mut Vec<WorkerEvent>) {
        self.kill_worker(s);
        s.generation += 1;
        if let Some(job) = s.current.take() {
            s.statuses.insert(job.id.clone(), JobStatus::Failed);
            events.push(WorkerEvent::error(
                &job.id,
                ErrorCode::Internal,
                format!("The job failed: {why}."),
                true,
            ));
        }
        self.dispatch(s, events);
    }

    fn log_stderr(&self, line: &str) {
        let path = self
            .lock()
            .current
            .as_ref()
            .and_then(|j| j.log.clone())
            .unwrap_or_else(|| self.inner.app_log.clone());
        let write = || -> std::io::Result<()> {
            if let Some(dir) = path.parent() {
                std::fs::create_dir_all(dir)?;
            }
            writeln!(
                OpenOptions::new().create(true).append(true).open(&path)?,
                "{line}"
            )
        };
        if let Err(e) = write() {
            tracing::warn!("could not write {}: {e}", path.display());
        }
    }
}
