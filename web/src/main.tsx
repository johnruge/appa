import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App.tsx";
// The fonts are served from this site, not a font service, so visitors' browsers ask no one else.
import "@fontsource-variable/fraunces/full.css";
import "@fontsource-variable/inter";
import "@fontsource-variable/libre-baskerville";
import "./styles.css";

// The board puts the list back where it was itself, after its jobs are drawn.
history.scrollRestoration = "manual";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
