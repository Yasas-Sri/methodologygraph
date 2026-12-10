import { hostOf, isRemote } from "./remote";
import { useSettingsStore } from "./settingsStore";

/** Persistent header badge while the provider is a remote endpoint (architecture.md §12). */
export function RemoteBadge() {
  const baseUrl = useSettingsStore((s) => s.settings?.provider.base_url);
  if (!baseUrl || !isRemote(baseUrl)) return null;
  return (
    <span
      role="status"
      title={`Paper text is sent to ${baseUrl} when extracting`}
      className="rounded bg-amber-100 px-2 py-0.5 text-xs font-medium text-amber-900"
    >
      Remote model: {hostOf(baseUrl)}
    </span>
  );
}
