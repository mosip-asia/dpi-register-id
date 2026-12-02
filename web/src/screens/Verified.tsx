import { Link, Navigate } from "@tanstack/react-router";
import { activityToken, activityUin } from "../api";
import { sameRegistration, useFlow } from "../flow";
import { ClearBrowser, Frame } from "../ui";

export function Verified() {
  const { fullName, verified, uin, proveUin, enrolled } = useFlow();
  const proven = (proveUin ?? "").trim();
  const ownId = enrolled && sameRegistration(proven, uin);
  const given = ownId ? (fullName.trim().split(/\s+/)[0] ?? "") : "";
  const title = given ? `It's you, ${given}` : "It's you";
  const showActivity = Boolean(activityToken()) && sameRegistration(activityUin(), proven);

  if (!verified || !proven) return <Navigate to="/prove/check" />;

  return (
    <Frame
      stepIndex={4}
      stepCount={4}
      kicker="Verified"
      title={title}
      aside={
        <p>
          The head turn was checked in this browser. This page does not issue a login token. Clear this browser before
          the next person steps up.
        </p>
      }
    >
      <div className="success">
        <p>The server matched this face to ID {proven}.</p>
      </div>
      <ClearBrowser />
      <div className="actions">
        {ownId ? (
          <Link to="/id" className="secondary">
            My ID
          </Link>
        ) : null}
        {showActivity ? (
          <Link to="/id/activity" className="secondary">
            My activity
          </Link>
        ) : null}
      </div>
    </Frame>
  );
}
