//! The Python worker process and its protocol messages (architecture.md §4–5,
//! schemas/worker-protocol.schema.json). One JSON object per line on stdin/stdout.

use std::collections::BTreeMap;
use std::io::{self, BufRead, BufReader, Write};
use std::path::PathBuf;
use std::process::{Child, ChildStderr, ChildStdin, ChildStdout, Command, Stdio};

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

/// How to start the worker. Dev: `uv run` in workers/document-worker; release: sidecar (P6).
#[derive(Debug, Clone)]
pub struct WorkerCommand {
    pub program: PathBuf,
    pub args: Vec<String>,
    pub cwd: Option<PathBuf>,
    pub env: BTreeMap<String, String>,
}

impl WorkerCommand {
    /// The worker from this repository, through uv (debug builds only).
    pub fn dev() -> Self {
        let project = PathBuf::from(concat!(
            env!("CARGO_MANIFEST_DIR"),
            "/../../../workers/document-worker"
        ));
        Self {
            program: "uv".into(),
            args: ["run", "--quiet", "--project"]
                .into_iter()
                .map(String::from)
                .chain([project.to_string_lossy().into_owned()])
                .chain(
                    ["python", "-m", "methodgraph_worker"]
                        .into_iter()
                        .map(String::from),
                )
                .collect(),
            cwd: Some(project),
            env: BTreeMap::new(),
        }
    }
}

/// Error codes from the protocol schema.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum ErrorCode {
    BadRequest,
    FileNotFound,
    PdfEncrypted,
    PdfNoText,
    ParserFailed,
    ProviderUnreachable,
    ProviderError,
    InvalidModelOutput,
    Cancelled,
    Internal,
}

/// A worker → Rust message. Parsing is the validation: unknown kinds, unknown fields, missing
/// fields and bad codes are all rejected, as the schema rejects them. Also the payload of the
/// `job-event` Tauri event (`JobEvent` in the UI).
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum WorkerEvent {
    Progress {
        id: String,
        stage: String,
        current: u64,
        total: Option<u64>,
        message: String,
    },
    Result {
        id: String,
        result: Map<String, Value>,
    },
    Error {
        id: String,
        code: ErrorCode,
        message: String,
        retryable: bool,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        details: Option<Map<String, Value>>,
    },
}

impl WorkerEvent {
    pub fn id(&self) -> &str {
        match self {
            Self::Progress { id, .. } | Self::Result { id, .. } | Self::Error { id, .. } => id,
        }
    }

    pub fn is_terminal(&self) -> bool {
        !matches!(self, Self::Progress { .. })
    }

    /// Parse and validate one line from the worker.
    pub fn parse(line: &str) -> Result<Self, String> {
        let event: Self = serde_json::from_str(line).map_err(|e| e.to_string())?;
        let n = event.id().len();
        if !(1..=64).contains(&n) {
            return Err(format!("id must be 1–64 characters, got {n}"));
        }
        Ok(event)
    }

    pub fn error(id: &str, code: ErrorCode, message: impl Into<String>, retryable: bool) -> Self {
        Self::Error {
            id: id.to_string(),
            code,
            message: message.into(),
            retryable,
            details: None,
        }
    }
}

/// A Rust → worker request line.
pub fn request_line(id: &str, method: &str, params: &Value) -> String {
    let mut line =
        serde_json::json!({"kind": "request", "id": id, "method": method, "params": params})
            .to_string();
    line.push('\n');
    line
}

/// A spawned worker with its pipes split out for the reader threads.
pub struct Spawned {
    pub child: Child,
    pub stdin: ChildStdin,
    pub stdout: ChildStdout,
    pub stderr: ChildStderr,
}

pub fn spawn(cmd: &WorkerCommand) -> io::Result<Spawned> {
    let mut command = Command::new(&cmd.program);
    command
        .args(&cmd.args)
        .envs(&cmd.env)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    if let Some(dir) = &cmd.cwd {
        command.current_dir(dir);
    }
    let mut child = command.spawn()?;
    let missing = || io::Error::other("worker pipe missing");
    let stdin = child.stdin.take().ok_or_else(missing)?;
    let stdout = child.stdout.take().ok_or_else(missing)?;
    let stderr = child.stderr.take().ok_or_else(missing)?;
    Ok(Spawned {
        child,
        stdin,
        stdout,
        stderr,
    })
}

pub fn write_line(stdin: &mut ChildStdin, line: &str) -> io::Result<()> {
    stdin.write_all(line.as_bytes())?;
    stdin.flush()
}

/// Lines of a pipe until EOF or a read error.
pub fn lines<R: io::Read>(r: R) -> impl Iterator<Item = String> {
    BufReader::new(r).lines().map_while(Result::ok)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_valid_events_and_rejects_invalid_ones() {
        assert!(
            WorkerEvent::parse(
                r#"{"kind":"progress","id":"j","stage":"s","current":1,"total":null,"message":"m"}"#
            )
            .is_ok()
        );
        assert!(WorkerEvent::parse(r#"{"kind":"result","id":"j","result":{}}"#).is_ok());
        assert!(
            WorkerEvent::parse(
                r#"{"kind":"error","id":"j","code":"cancelled","message":"m","retryable":true}"#
            )
            .is_ok()
        );
        for bad in [
            "not json",
            r#"{"kind":"request","id":"j","method":"health","params":{}}"#,
            r#"{"kind":"result","id":"j","result":{},"extra":1}"#,
            r#"{"kind":"error","id":"j","code":"oops","message":"m","retryable":true}"#,
            r#"{"kind":"progress","id":"j","stage":"s","current":-1,"total":null,"message":"m"}"#,
            r#"{"kind":"result","id":"","result":{}}"#,
            r#"{"kind":"result","result":{}}"#,
        ] {
            assert!(WorkerEvent::parse(bad).is_err(), "{bad}");
        }
    }

    #[test]
    fn events_serialize_back_to_the_protocol_shape() {
        let e = WorkerEvent::error("j1", ErrorCode::Internal, "worker exited", true);
        assert_eq!(
            serde_json::to_value(&e).unwrap(),
            serde_json::json!({"kind":"error","id":"j1","code":"internal","message":"worker exited","retryable":true})
        );
    }
}
