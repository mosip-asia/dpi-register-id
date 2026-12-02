import { Link, Navigate } from "@tanstack/react-router";
import { useFlow } from "../flow";
import { ClearBrowser, Frame } from "../ui";

export function Verified() {
  const { fullName, verified, uin } = useFlow();
  const given = fullName.trim().split(/\s+/)[0] ?? "";
  const title = given ? `It's you, ${given}` : "It's you";

  if (!verified) return <Navigate to="/prove/check" />;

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
        <p>The server matched this face to ID {uin}.</p>
      </div>
      <ClearBrowser />
      <div className="actions">
        <Link to="/id" className="secondary">
          My ID
        </Link>
        <Link to="/id/activity" className="secondary">
          My activity
        </Link>
      </div>
    </Frame>
  );
}
