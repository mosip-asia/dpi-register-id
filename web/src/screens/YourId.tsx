import { Link, useNavigate } from "@tanstack/react-router";
import { useRef, useState } from "react";
import { ApiError, lookupRegistration } from "../api";
import { useFlow } from "../flow";
import { uinFromQrFile } from "../qr";
import { Frame } from "../ui";

export function YourId() {
  const navigate = useNavigate();
  const { proveUin, setProveUin } = useFlow();
  const proveUinRef = useRef(proveUin);
  proveUinRef.current = proveUin;
  const [reading, setReading] = useState(false);
  const [checking, setChecking] = useState(false);
  const [qrError, setQrError] = useState<string | null>(null);
  const [lookupError, setLookupError] = useState<string | null>(null);
  const empty = (proveUin ?? "").trim() === "";

  function setNumber(value: string) {
    setProveUin(value);
    setLookupError(null);
  }

  async function onQrFile(file: File | undefined) {
    if (!file) return;
    setReading(true);
    setQrError(null);
    setLookupError(null);
    try {
      const found = await uinFromQrFile(file);
      if (!found) {
        setQrError("That image does not contain a registration QR code. Use the code from your ID, or type the number.");
        return;
      }
      setProveUin(found);
    } catch {
      setQrError("That image could not be read. Try the saved QR code, or a clearer photo of it.");
    } finally {
      setReading(false);
    }
  }

  async function onContinue() {
    const number = (proveUin ?? "").replace(/\s+/g, "");
    if (!number || checking) return;
    setChecking(true);
    setLookupError(null);
    try {
      const result = await lookupRegistration(number);
      if ((proveUinRef.current ?? "").replace(/\s+/g, "") !== number) return;
      if (!result.found) {
        setLookupError(result.message || "No ID with that number.");
        return;
      }
      if (number !== proveUin) setProveUin(number);
      navigate({ to: "/prove/check" });
    } catch (caught) {
      setLookupError(
        caught instanceof ApiError ? caught.message : "The ID could not be checked. Try again.",
      );
    } finally {
      setChecking(false);
    }
  }

  return (
    <Frame stepIndex={2} stepCount={4} kicker="Your ID" title="Which ID is yours?">
      <div className="stack">
        <label>
          ID number
          <input
            value={proveUin ?? ""}
            autoComplete="off"
            onChange={(event) => setNumber(event.target.value)}
          />
        </label>
        <div className="qr-upload">
          <p>Upload the QR code from your ID. The face check still confirms it is you.</p>
          <label className="secondary file-button">
            {reading ? "Reading the QR code…" : "Upload QR code"}
            <input
              type="file"
              accept="image/*"
              disabled={reading}
              onChange={(event) => {
                const file = event.target.files?.[0];
                event.target.value = "";
                void onQrFile(file);
              }}
            />
          </label>
        </div>
        {qrError ? (
          <p className="note" role="alert">
            {qrError}
          </p>
        ) : null}
        {lookupError ? (
          <p className="note" role="alert">
            {lookupError}
          </p>
        ) : null}
        <p>The number and the QR code are on the ready screen after enrollment.</p>
      </div>
      <div className="actions">
        <button
          type="button"
          className="primary"
          disabled={empty || checking}
          aria-busy={checking}
          onClick={() => void onContinue()}
        >
          {checking ? "Checking the ID…" : "Continue"}
        </button>
        <Link to="/prove" className="quiet">
          Back
        </Link>
      </div>
    </Frame>
  );
}
