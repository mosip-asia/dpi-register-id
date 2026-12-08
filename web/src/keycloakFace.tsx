// Face check on the Keycloak login page (second stage, after the UIN).
// The Keycloak plug-in renders a page with #register-id-face and a form, and
// loads this script from register-id. Nothing here calls the register-id API:
// the result goes to Keycloak, and the plug-in checks it with register-id
// server to server.
import { createRoot } from "react-dom/client";
import { meanDescriptor } from "./api";
import { setModelUrl } from "./face/engine";
import { FaceScanner } from "./face/FaceScanner";
import type { ScanResult } from "./face/useFaceScan";
import "./keycloakFace.css";

function submit(form: HTMLFormElement, host: HTMLElement, result: ScanResult) {
  const field = form.elements.namedItem("faceResult");
  if (!(field instanceof HTMLInputElement)) return;
  field.value = JSON.stringify({
    probeDescriptor: meanDescriptor(result.descriptors),
    liveness: {
      challengeId: result.challengeId,
      engine: result.engine,
      blinkCount: result.blinkCount,
      sweepYaws: result.sweepYaws,
    },
  });
  host.setAttribute("aria-busy", "true");
  host.textContent = "Checking your face…";
  form.submit();
}

function start() {
  const host = document.getElementById("register-id-face");
  const form = document.getElementById("register-id-face-form");
  if (!host || !(form instanceof HTMLFormElement)) return;
  const { challengeId = "", requiredBlinks = "0", modelUrl = "" } = host.dataset;
  if (!challengeId) return;
  if (modelUrl) setModelUrl(modelUrl);
  createRoot(host).render(
    <FaceScanner
      mode="check"
      challengeId={challengeId}
      requiredBlinks={Number(requiredBlinks) || 0}
      onDone={(result) => submit(form, host, result)}
    />,
  );
}

if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
else start();
