import { Link } from "@tanstack/react-router";
import { useEffect, useState } from "react";
import { activityToken, activityUin, lookupRegistration } from "../api";
import { IdCard } from "../IdCard";
import { sameRegistration, useFlow } from "../flow";
import { ClearBrowser, CopyValue, Frame, UpdateDetailsControl } from "../ui";

type Existence = "checking" | "found" | "missing" | "failed";

export function MyId() {
  const { fullName, dateOfBirth, uin, enrolled, recordStatus, setProveUin } = useFlow();
  const number = (uin ?? "").trim();
  const issuedNumber = enrolled && number !== "";
  const [attempt, setAttempt] = useState(0);
  const [existence, setExistence] = useState<Existence | "none">(issuedNumber ? "checking" : "none");

  useEffect(() => {
    if (!issuedNumber) {
      setExistence("none");
      return;
    }
    let active = true;
    setExistence("checking");
    lookupRegistration(number)
      .then((result) => {
        if (active) setExistence(result.found ? "found" : "missing");
      })
      .catch(() => {
        if (active) setExistence("failed");
      });
    return () => {
      active = false;
    };
  }, [issuedNumber, number, attempt]);

  const showCard = issuedNumber && (existence === "found" || existence === "failed");

  return (
    <Frame title="My ID">
      {existence === "checking" ? (
        <p className="status" role="status">
          Checking this ID…
        </p>
      ) : null}
      {showCard ? (
        <div className="stack">
          <div className="uin-row">
            <p className="uin">{number}</p>
            <CopyValue value={number} />
          </div>
          <IdCard uin={number} fullName={fullName} dateOfBirth={dateOfBirth} />
          {existence === "failed" ? (
            <p className="note" role="alert">
              The ID could not be checked. Try again.
            </p>
          ) : null}
        </div>
      ) : existence === "checking" ? null : (
        <div className="panel">
          <p>
            {existence === "missing"
              ? "No ID with that number."
              : "No ID yet"}
          </p>
        </div>
      )}
      <ClearBrowser />
      {recordStatus && showCard ? <p>Record status: {recordStatus}</p> : null}
      <p>A face check is a match only when the server says so.</p>
      <p>This page does not hold a login token.</p>
      <div className="actions">
        {showCard ? (
          <Link to="/prove" className="primary" onClick={() => setProveUin(number)}>
            Use this ID
          </Link>
        ) : existence === "failed" ? (
          <button type="button" className="primary" onClick={() => setAttempt((current) => current + 1)}>
            Try again
          </button>
        ) : existence === "checking" || enrolled ? null : (
          <Link to="/enroll/consent" className="primary">
            Start enrollment
          </Link>
        )}
        <UpdateDetailsControl />
        {activityToken() && sameRegistration(activityUin(), number) ? (
          <Link to="/id/activity" className="secondary">
            My activity
          </Link>
        ) : null}
      </div>
    </Frame>
  );
}
