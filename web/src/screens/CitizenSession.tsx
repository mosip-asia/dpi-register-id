import { useEffect, useState } from "react";
import { ApiError, loginLogout, loginSession } from "../api";
import { Frame } from "../ui";

export function CitizenSession() {
  const notice = new URLSearchParams(window.location.search).get("notice");
  const [phase, setPhase] = useState<"loading" | "in" | "out">("loading");
  const [uin, setUin] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    loginSession()
      .then((session) => {
        if (!active) return;
        if (!session) {
          setPhase("out");
          return;
        }
        setUin(session.uin ?? null);
        setPhase("in");
      })
      .catch((caught: unknown) => {
        if (!active) return;
        setPhase("out");
        setError(caught instanceof ApiError ? caught.message : "The sign-in could not be read.");
      });
    return () => {
      active = false;
    };
  }, []);

  async function onLogout() {
    await loginLogout();
    window.location.assign("/");
  }

  return (
    <Frame kicker="Sign in" title={phase === "in" ? "You are signed in" : "Sign in"}>
      <div className="stack">
        {notice === "failed" ? (
          <p className="note" role="alert">
            Sign-in did not finish. Start again from Log in.
          </p>
        ) : null}
        {error ? (
          <p className="note" role="alert">
            {error}
          </p>
        ) : null}
        {phase === "loading" ? <p className="status">Checking this sign-in…</p> : null}
        {phase === "out" ? (
          <div className="actions">
            <a className="primary" href="/api/login/start">
              Log in
            </a>
          </div>
        ) : null}
        {phase === "in" ? (
          <>
            <p className="status" role="status">
              {uin ? `Signed in for ID ${uin}.` : "Signed in. This account has no registration number."}
            </p>
            <div className="actions">
              <button type="button" className="secondary" onClick={() => void onLogout()}>
                Log out
              </button>
            </div>
          </>
        ) : null}
      </div>
    </Frame>
  );
}
