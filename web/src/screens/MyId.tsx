import { Link, useNavigate } from "@tanstack/react-router";
import { useEffect, useState } from "react";
import { activityToken, activityUin, ApiError, loginLogout, myDetails, saveActivityToken } from "../api";
import { IdCard } from "../IdCard";
import { sameRegistration, useFlow } from "../flow";
import { ClearBrowser, CopyValue, Frame } from "../ui";

/** My ID needs a login with ID number + face. Without one, the page sends you to Log in. */
const LOGIN_FOR_MY_ID = "/api/login/start?return=/id";

type View =
  | { phase: "checking" }
  | { phase: "login" }
  | { phase: "no-id" }
  | { phase: "missing" }
  | { phase: "failed"; message: string }
  | { phase: "in"; uin: string; details: Record<string, string> };

/** Schema 0.1 fields, in the order they are shown. */
const FIELDS: ReadonlyArray<readonly [string, string]> = [
  ["fullName", "Full name"],
  ["dateOfBirth", "Date of birth"],
  ["gender", "Gender"],
  ["phone", "Phone"],
  ["email", "Email"],
  ["addressLine1", "Address line 1"],
  ["addressLine2", "Address line 2"],
  ["addressLine3", "Address line 3"],
  ["zone", "Zone"],
  ["city", "City"],
  ["province", "Province"],
  ["region", "Region"],
  ["postalCode", "Postal code"],
  ["referenceIdentityNumber", "Reference ID number"],
];

export function MyId() {
  const { setProveUin } = useFlow();
  const navigate = useNavigate();
  const [view, setView] = useState<View>({ phase: "checking" });
  const [attempt, setAttempt] = useState(0);
  const [leaving, setLeaving] = useState(false);

  useEffect(() => {
    let active = true;
    setView({ phase: "checking" });
    myDetails()
      .then((result) => {
        if (!active) return;
        if (result === null) {
          setView({ phase: "login" });
          window.location.assign(LOGIN_FOR_MY_ID);
        } else if (!result.uin) {
          setView({ phase: "no-id" });
        } else {
          saveActivityToken(result.activityToken, result.uin);
          setView({ phase: "in", uin: result.uin, details: result.details ?? {} });
        }
      })
      .catch((caught: unknown) => {
        if (!active) return;
        if (caught instanceof ApiError && caught.status === 404) setView({ phase: "missing" });
        else setView({ phase: "failed", message: caught instanceof ApiError ? caught.message : "Your ID could not be loaded." });
      });
    return () => {
      active = false;
    };
  }, [attempt]);

  async function onLogout() {
    setLeaving(true);
    await loginLogout();
    void navigate({ to: "/" });
  }

  return (
    <Frame title="My ID">
      {view.phase === "checking" ? (
        <p className="status" role="status">
          Checking your login…
        </p>
      ) : null}
      {view.phase === "login" ? (
        <p className="status" role="status">
          Opening Log in. You will confirm it is you with your ID number and face.
        </p>
      ) : null}
      {view.phase === "no-id" ? (
        <div className="panel">
          <p>This account has no ID number. Staff accounts use the Staff page.</p>
        </div>
      ) : null}
      {view.phase === "missing" ? (
        <div className="panel">
          <p>No ID with that number.</p>
        </div>
      ) : null}
      {view.phase === "failed" ? (
        <p className="note" role="alert">
          {view.message}
        </p>
      ) : null}
      {view.phase === "in" ? (
        <div className="stack">
          <div className="uin-row">
            <p className="uin">{view.uin}</p>
            <CopyValue value={view.uin} />
          </div>
          <IdCard uin={view.uin} fullName={view.details.fullName ?? ""} dateOfBirth={view.details.dateOfBirth ?? ""} />
          <dl className="my-details">
            {FIELDS.filter(([key]) => view.details[key]).map(([key, label]) => (
              <div key={key}>
                <dt>{label}</dt>
                <dd>{view.details[key]}</dd>
              </div>
            ))}
          </dl>
        </div>
      ) : null}
      {view.phase === "in" || view.phase === "no-id" || view.phase === "missing" ? <ClearBrowser /> : null}
      <div className="actions">
        {view.phase === "in" ? (
          <Link to="/prove/id" className="primary" onClick={() => setProveUin(view.uin)}>
            Use this ID
          </Link>
        ) : null}
        {view.phase === "in" && activityToken() && sameRegistration(activityUin(), view.uin) ? (
          <Link to="/id/activity" className="secondary">
            My activity
          </Link>
        ) : null}
        {view.phase === "failed" ? (
          <button type="button" className="primary" onClick={() => setAttempt((current) => current + 1)}>
            Try again
          </button>
        ) : null}
        {view.phase === "in" || view.phase === "no-id" || view.phase === "missing" ? (
          <button type="button" className="secondary" disabled={leaving} onClick={() => void onLogout()}>
            {leaving ? "Logging out…" : "Log out"}
          </button>
        ) : null}
      </div>
    </Frame>
  );
}
