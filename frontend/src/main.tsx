import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import { enableColumnResize } from "./components/ColumnResize";
import "./styles/tokens.css";
import "./styles/ui.css";

enableColumnResize(); // every table's columns can be resized (TABLES rule 6)

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
