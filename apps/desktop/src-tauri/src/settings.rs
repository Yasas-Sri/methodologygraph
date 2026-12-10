//! App settings (architecture.md §12) in `<app config dir>/settings.json`. Holds the *name* of
//! the env var with the API key, never a key (CLAUDE.md rule 9, ADR 0002).

use std::fs;
use std::path::{Path, PathBuf};

use serde::{Deserialize, Serialize};

use crate::fs_util::atomic_write;

pub const SETTINGS_FILE: &str = "settings.json";

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Settings {
    pub provider: Provider,
    pub parser: Parser,
    pub remote_warning_acknowledged: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Provider {
    pub kind: ProviderKind,
    pub base_url: String,
    pub model: String,
    pub api_key_env: Option<String>,
    pub temperature: f64,
    pub max_tokens: u32,
    pub structured_output: StructuredOutput,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum ProviderKind {
    /// Chat completions: OpenAI, Gemini, OpenRouter, local servers… (ADR 0002, 0008).
    OpenaiCompatible,
    /// Claude through Anthropic's native Messages API (ADR 0008).
    Anthropic,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum StructuredOutput {
    JsonSchema,
    JsonObject,
    None,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Parser {
    Docling,
    Pymupdf,
}

impl Default for Settings {
    fn default() -> Self {
        Self {
            provider: Provider {
                kind: ProviderKind::OpenaiCompatible,
                base_url: "http://127.0.0.1:8080/v1".into(),
                model: "local-model".into(),
                api_key_env: None,
                temperature: 0.0,
                max_tokens: 2048,
                structured_output: StructuredOutput::JsonSchema,
            },
            parser: Parser::Docling,
            remote_warning_acknowledged: false,
        }
    }
}

#[derive(Debug, thiserror::Error)]
pub enum SettingsError {
    #[error("invalid settings: {0}")]
    Invalid(String),
    #[error(
        "{0} is a remote endpoint: paper text would leave this machine. Confirm it by saving it in Settings first."
    )]
    RemoteNotConfirmed(String),
    #[error("{path}: {source}")]
    Io {
        path: PathBuf,
        source: std::io::Error,
    },
}

impl Settings {
    pub fn validate(&self) -> Result<(), SettingsError> {
        let bad = |m: String| Err(SettingsError::Invalid(m));
        let p = &self.provider;
        match url::Url::parse(&p.base_url) {
            Ok(u) if matches!(u.scheme(), "http" | "https") && u.host().is_some() => {}
            _ => return bad(format!("base URL '{}' must be an http(s) URL", p.base_url)),
        }
        if p.model.trim().is_empty() {
            return bad("model must not be empty".into());
        }
        if p.kind == ProviderKind::Anthropic && p.structured_output == StructuredOutput::JsonObject
        {
            return bad("Anthropic has no JSON-object mode: use JSON schema or none".into());
        }
        if !(0.0..=2.0).contains(&p.temperature) {
            return bad("temperature must be between 0 and 2".into());
        }
        if p.max_tokens == 0 {
            return bad("max tokens must be at least 1".into());
        }
        if let Some(name) = &p.api_key_env
            && !is_env_var_name(name)
        {
            return bad(
                "API key env var must be a variable *name* like OPENAI_API_KEY (letters, digits, _), not the key itself"
                    .into(),
            );
        }
        Ok(())
    }
}

impl Settings {
    /// The worker protocol's `provider` object, for any request that sends text to the model.
    /// Refuses a remote endpoint the user hasn't confirmed (architecture.md §12).
    pub fn worker_provider(&self) -> Result<serde_json::Value, SettingsError> {
        let url = &self.provider.base_url;
        if is_remote(url) && !self.remote_warning_acknowledged {
            return Err(SettingsError::RemoteNotConfirmed(url.clone()));
        }
        serde_json::to_value(&self.provider).map_err(|e| SettingsError::Invalid(e.to_string()))
    }
}

/// Same rule as the UI's `isRemote`: anything but localhost, 127.0.0.0/8 and ::1 is remote. An
/// unparsable URL counts as remote, so the gate fails closed.
pub fn is_remote(base_url: &str) -> bool {
    use url::Host;
    match url::Url::parse(base_url)
        .ok()
        .as_ref()
        .and_then(url::Url::host)
    {
        Some(Host::Domain(d)) => !d.eq_ignore_ascii_case("localhost"),
        Some(Host::Ipv4(ip)) => !ip.is_loopback(),
        Some(Host::Ipv6(ip)) => !ip.is_loopback(),
        None => true,
    }
}

/// `OPENAI_API_KEY`-style: starts with a letter or `_`, then letters, digits or `_`, at most 64
/// characters. Most keys (`sk-…`, long random strings) fail this, so a pasted key is refused.
fn is_env_var_name(s: &str) -> bool {
    let mut chars = s.chars();
    s.len() <= 64
        && chars
            .next()
            .is_some_and(|c| c.is_ascii_alphabetic() || c == '_')
        && chars.all(|c| c.is_ascii_alphanumeric() || c == '_')
}

/// Load settings; defaults if the file is missing. An unreadable file also gives defaults
/// (logged) rather than blocking the app; it is replaced on the next save.
pub fn load(dir: &Path) -> Settings {
    let path = dir.join(SETTINGS_FILE);
    let parsed = match fs::read(&path) {
        Ok(bytes) => serde_json::from_slice::<Settings>(&bytes).map_err(|e| e.to_string()),
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => return Settings::default(),
        Err(e) => Err(e.to_string()),
    };
    match parsed.and_then(|s| s.validate().map(|()| s).map_err(|e| e.to_string())) {
        Ok(s) => s,
        Err(e) => {
            tracing::warn!("{}: {e}; using default settings", path.display());
            Settings::default()
        }
    }
}

pub fn save(dir: &Path, settings: &Settings) -> Result<(), SettingsError> {
    settings.validate()?;
    let io = |path: &Path| {
        let path = path.to_path_buf();
        move |source| SettingsError::Io { path, source }
    };
    fs::create_dir_all(dir).map_err(io(dir))?;
    let path = dir.join(SETTINGS_FILE);
    let mut json =
        serde_json::to_vec_pretty(settings).map_err(|e| SettingsError::Invalid(e.to_string()))?;
    json.push(b'\n');
    atomic_write(&path, &json).map_err(io(&path))
}
