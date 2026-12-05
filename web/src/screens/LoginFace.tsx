import { lazy, Suspense, useEffect, useState } from "react";
import {
  ApiError,
  clearActivityToken,
  faceLoginTarget,
  getFaceChallenge,
  loginWithFace,
  lookupRegistration,
  meanDescriptor,
  saveActivityToken,
  type FaceChallenge,
} from "../api";
import type { ScanResult } from "../face/useFaceScan";
import { Frame } from "../ui";

const FaceScanner = lazy(() =>
  import("../face/FaceScanner").then((mod) => ({ default: mod.FaceScanner })),
);

function loginQuery() {
  const params = new URLSearchParams(window.location.search);
  return {
    attempt: params.get("attempt") ?? "",
    returnTo: params.get("return") ?? "",
  };
}

function postCode(returnTo: string, loginCode: string, uin: string) {
  const form = document.createElement("form");
  form.method = "POST";
  form.action = returnTo;
  form.acceptCharset = "UTF-8";
  for (const [name, value] of [
    ["loginCode", loginCode],
    ["uin", uin],
  ] as const) {
    const input = document.createElement("input");
    input.type = "hidden";
    input.name = name;
    input.value = value;
    form.appendChild(input);
  }
  document.body.appendChild(form);
  form.submit();
}

export function LoginFace() {
  const [{ attempt, returnTo }] = useState(loginQuery);
  const [uin, setUin] = useState("");
  const [ready, setReady] = useState(false);
  const [challenge, setChallenge] = useState<FaceChallenge | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [checking, setChecking] = useState(false);
  const [verifying, setVerifying] = useState(false);
  const [sending, setSending] = useState(false);

  useEffect(() => {
    if (!attempt || !returnTo) return;
    let active = true;
    faceLoginTarget(returnTo)
      .then(() => {
        if (active) setReady(true);
      })
      .catch((caught: unknown) => {
        if (!active) return;
        setError(caught instanceof ApiError ? caught.message : "This login cannot continue.");
      });
    return () => {
      active = false;
    };
  }, [attempt, returnTo]);

  async function onContinue() {
    const number = uin.replace(/\s+/g, "");
    if (!number || checking) return;
    setChecking(true);
    setError(null);
    try {
      const result = await lookupRegistration(number);
      if (!result.found) {
        setError(result.message || "No ID with that number.");
        return;
      }
      setUin(number);
      setChallenge(await getFaceChallenge("check"));
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : "The ID could not be checked. Try again.");
    } finally {
      setChecking(false);
    }
  }

  async function onDone(result: ScanResult) {
    const checked = uin.replace(/\s+/g, "");
    setVerifying(true);
    setError(null);
    try {
      const verdict = await loginWithFace({
        uin: checked,
        attempt,
        probeDescriptor: meanDescriptor(result.descriptors),
        liveness: {
          challengeId: result.challengeId,
          engine: result.engine,
          blinkCount: result.blinkCount,
          sweepYaws: result.sweepYaws,
        },
      });
      const subject = verdict.citizen?.uin || checked;
      if (verdict.activityToken) saveActivityToken(verdict.activityToken, subject);
      else clearActivityToken();
      if (!verdict.isFaceMatch || !verdict.loginCode) {
        setVerifying(false);
        setChallenge(null);
        setError(
          verdict.isFaceMatch
            ? "The face matched, but this login was not accepted."
            : (verdict.message ?? "The face did not match this ID."),
        );
        return;
      }
      setSending(true);
      postCode(returnTo, verdict.loginCode, subject);
    } catch (caught) {
      clearActivityToken();
      setVerifying(false);
      setError(caught instanceof ApiError ? caught.message : "The face check could not be sent.");
    }
  }

  const missing = !attempt || !returnTo;

  return (
    <Frame
      kicker="Sign in"
      title="Log in with your face"
      lede={challenge ? "Look at the camera and follow the steps." : "Type your ID number, then look at the camera."}
    >
      <div className="stack">
        {missing ? (
          <p className="note" role="alert">
            This page opens from Log in.
          </p>
        ) : null}
        {error ? (
          <p className="note" role="alert">
            {error}
          </p>
        ) : null}
        {!missing && !ready && !error ? <p className="status">Checking this login…</p> : null}
        {ready && !challenge && !verifying && !sending ? (
          <>
            <label>
              ID number
              <input value={uin} autoComplete="off" onChange={(event) => setUin(event.target.value)} />
            </label>
            <div className="actions">
              <button type="button" className="primary" disabled={checking || uin.trim() === ""} onClick={() => void onContinue()}>
                {checking ? "Checking this ID…" : "Continue"}
              </button>
            </div>
          </>
        ) : null}
        {sending ? (
          <p className="status" role="status" aria-busy="true">
            Sending you back to sign-in…
          </p>
        ) : null}
        {verifying && !sending ? (
          <p className="status" role="status" aria-busy="true">
            Confirming with the server…
          </p>
        ) : null}
        {ready && challenge && !verifying && !sending ? (
          <Suspense fallback={<p className="status">Getting the face check ready…</p>}>
            <FaceScanner
              key={challenge.challengeId}
              mode="check"
              challengeId={challenge.challengeId}
              requiredBlinks={challenge.requiredBlinks}
              onDone={(result) => void onDone(result)}
            />
          </Suspense>
        ) : null}
      </div>
    </Frame>
  );
}
