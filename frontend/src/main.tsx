import { createRoot } from "react-dom/client";
import { InternationalizationProvider } from "@astryxdesign/core/i18n";
import koKR from "@astryxdesign/core/locales/ko-KR.generated.js";
import App from "./App";
import "./styles.css";

createRoot(document.getElementById("root")!).render(
  <InternationalizationProvider locale="ko-KR" messages={{ "ko-KR": koKR }}>
    <App />
  </InternationalizationProvider>,
);
