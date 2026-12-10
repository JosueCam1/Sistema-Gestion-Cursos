import React from "react";
import { createRoot } from "react-dom/client";
import App from "./App.jsx";
import { ConnectedPortal } from "./pages/ConnectedPortal.jsx";
import "./styles.css";
import "./connected.css";
import "./portal-controls.css";

const useBackend = import.meta.env.VITE_USE_BACKEND === "true";

createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    {useBackend ? <ConnectedPortal /> : <App />}
  </React.StrictMode>,
);
