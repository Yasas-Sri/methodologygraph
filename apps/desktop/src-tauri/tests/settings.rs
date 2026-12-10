//! P1-05 acceptance (Rust side): settings persist across restarts; no API key value is ever
//! written to disk.

use std::fs;

use methodgraph_lib::settings::{
    self, Parser, ProviderKind, SETTINGS_FILE, Settings, SettingsError, StructuredOutput,
};

#[test]
fn defaults_when_missing_and_persist_across_restarts() {
    let dir = tempfile::tempdir().unwrap();
    assert_eq!(settings::load(dir.path()), Settings::default());

    let mut s = Settings::default();
    s.provider.base_url = "https://api.example.com/v1".into();
    s.provider.model = "big-model".into();
    s.provider.api_key_env = Some("EXAMPLE_API_KEY".into());
    s.provider.temperature = 0.2;
    s.parser = Parser::Pymupdf;
    s.remote_warning_acknowledged = true;
    settings::save(dir.path(), &s).unwrap();

    assert_eq!(
        settings::load(dir.path()),
        s,
        "a fresh load (app restart) sees the saved values"
    );
}

#[test]
fn no_api_key_value_reaches_the_disk() {
    let dir = tempfile::tempdir().unwrap();
    let secret = "sk-test-0123456789abcdefSECRET";
    // Settings code never reads env vars, so a key can only reach the file as data passed
    // in. Try each way: as the env var name, as an extra field, in a hand-edited file.
    let mut s = Settings::default();
    s.provider.api_key_env = Some(secret.into());
    assert!(
        matches!(
            settings::save(dir.path(), &s),
            Err(SettingsError::Invalid(_))
        ),
        "a key pasted as the env var name is refused"
    );

    let with_key_field = serde_json::json!({
        "provider": {"kind": "openai_compatible", "base_url": "http://127.0.0.1:8080/v1", "model": "m",
                     "api_key_env": null, "api_key": secret, "temperature": 0, "max_tokens": 10,
                     "structured_output": "json_schema"},
        "parser": "docling", "remote_warning_acknowledged": false
    });
    assert!(
        serde_json::from_value::<Settings>(with_key_field).is_err(),
        "an api_key field is rejected"
    );

    s.provider.api_key_env = Some("MY_KEY".into());
    settings::save(dir.path(), &s).unwrap();
    let on_disk = fs::read_to_string(dir.path().join(SETTINGS_FILE)).unwrap();
    assert!(!on_disk.contains(secret));
    assert!(on_disk.contains("\"api_key_env\": \"MY_KEY\""));

    // A settings file someone edited by hand to hold a key is ignored, not loaded.
    fs::write(
        dir.path().join(SETTINGS_FILE),
        on_disk.replace(
            "\"api_key_env\": \"MY_KEY\"",
            &format!("\"api_key_env\": \"MY_KEY\", \"api_key\": \"{secret}\""),
        ),
    )
    .unwrap();
    assert_eq!(settings::load(dir.path()), Settings::default());
}

#[test]
fn invalid_values_are_refused() {
    let dir = tempfile::tempdir().unwrap();
    let cases: [fn(&mut Settings); 6] = [
        |s| s.provider.base_url = "not a url".into(),
        |s| s.provider.base_url = "file:///etc/passwd".into(),
        |s| s.provider.model = " ".into(),
        |s| s.provider.temperature = 3.0,
        |s| s.provider.max_tokens = 0,
        |s| s.provider.api_key_env = Some("1BAD".into()),
    ];
    for change in cases {
        let mut s = Settings::default();
        change(&mut s);
        assert!(
            matches!(
                settings::save(dir.path(), &s),
                Err(SettingsError::Invalid(_))
            ),
            "{s:?}"
        );
    }
    assert!(!dir.path().join(SETTINGS_FILE).exists(), "nothing written");
}

#[test]
fn anthropic_kind_round_trips_and_has_no_json_object_mode() {
    let dir = tempfile::tempdir().unwrap();
    let mut s = Settings::default();
    s.provider.kind = ProviderKind::Anthropic;
    s.provider.base_url = "https://api.anthropic.com".into();
    s.provider.api_key_env = Some("ANTHROPIC_API_KEY".into());
    s.provider.structured_output = StructuredOutput::JsonObject;
    assert!(matches!(
        settings::save(dir.path(), &s),
        Err(SettingsError::Invalid(_))
    ));

    s.provider.structured_output = StructuredOutput::JsonSchema;
    settings::save(dir.path(), &s).unwrap();
    let on_disk = fs::read_to_string(dir.path().join(SETTINGS_FILE)).unwrap();
    assert!(on_disk.contains("\"kind\": \"anthropic\""));
    assert_eq!(settings::load(dir.path()), s);
}
