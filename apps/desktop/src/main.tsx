import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import { BackendProvider } from "./lib/backend/BackendProvider";
import { MockBackend } from "./lib/backend/mock/MockBackend";
import "./index.css";

const root = document.getElementById("root");
if (!root) throw new Error("missing #root element");

// TauriBackend arrives in P1-03; until then the app always runs on the HyRe fixture.
createRoot(root).render(
  <StrictMode>
    <BackendProvider backend={new MockBackend()}>
      <App />
    </BackendProvider>
  </StrictMode>,
);
