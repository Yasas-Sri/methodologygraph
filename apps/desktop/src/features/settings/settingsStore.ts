import { create } from "zustand";
import type { Backend, Settings } from "../../lib/backend/Backend";

interface SettingsState {
  settings: Settings | null;
  load: (backend: Backend) => Promise<void>;
  save: (backend: Backend, s: Settings) => Promise<void>;
}

/** Loaded once at startup; headers read it for the remote badge. */
export const useSettingsStore = create<SettingsState>((set) => ({
  settings: null,
  load: async (backend) => set({ settings: await backend.getSettings() }),
  save: async (backend, s) => {
    await backend.saveSettings(s);
    set({ settings: s });
  },
}));
