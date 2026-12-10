// Starting points for the provider settings (ADR 0008). They fill kind, base URL and the
// *name* of the key's env var; the model name stays the user's choice.

import type { Settings } from "../../lib/backend/Backend";

type Provider = Settings["provider"];

export interface Preset {
  label: string;
  kind: Provider["kind"];
  base_url: string;
  api_key_env: string | null;
}

export const PRESETS: Preset[] = [
  {
    label: "llama.cpp server (local)",
    kind: "openai_compatible",
    base_url: "http://127.0.0.1:8080/v1",
    api_key_env: null,
  },
  {
    label: "Ollama (local)",
    kind: "openai_compatible",
    base_url: "http://localhost:11434/v1",
    api_key_env: null,
  },
  {
    label: "Anthropic (Claude)",
    kind: "anthropic",
    base_url: "https://api.anthropic.com",
    api_key_env: "ANTHROPIC_API_KEY",
  },
  {
    label: "OpenAI",
    kind: "openai_compatible",
    base_url: "https://api.openai.com/v1",
    api_key_env: "OPENAI_API_KEY",
  },
  {
    label: "Google Gemini",
    kind: "openai_compatible",
    base_url: "https://generativelanguage.googleapis.com/v1beta/openai/",
    api_key_env: "GEMINI_API_KEY",
  },
  {
    label: "OpenRouter",
    kind: "openai_compatible",
    base_url: "https://openrouter.ai/api/v1",
    api_key_env: "OPENROUTER_API_KEY",
  },
];

/** Apply a preset; Anthropic has no JSON-object mode, so that falls back to JSON schema. */
export function applyPreset(provider: Provider, preset: Preset): Provider {
  const structured_output =
    preset.kind === "anthropic" && provider.structured_output === "json_object"
      ? "json_schema"
      : provider.structured_output;
  return {
    ...provider,
    kind: preset.kind,
    base_url: preset.base_url,
    api_key_env: preset.api_key_env,
    structured_output,
  };
}
