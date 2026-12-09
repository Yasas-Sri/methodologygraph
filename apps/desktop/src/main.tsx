import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import { BackendProvider } from "./lib/backend/BackendProvider";
import { MockBackend } from "./lib/backend/mock/MockBackend";
import { TauriBackend, isTauri } from "./lib/backend/tauri/TauriBackend";
import "./index.css";

const root = document.getElementById("root");
if (!root) throw new Error("missing #root element");

// The real backend inside Tauri; the fixtures in a plain browser or with `pnpm dev:mock`.
const backend =
  isTauri() && import.meta.env.MODE !== "mock" ? new TauriBackend() : new MockBackend();

createRoot(root).render(
  <StrictMode>
    <BackendProvider backend={backend}>
      <App />
    </BackendProvider>
  </StrictMode>,
);
