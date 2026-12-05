import { Navigate } from "@tanstack/react-router";
import { sameRegistration, useFlow } from "../flow";
import { ClearBrowser, Frame, proveStepCount } from "../ui";

export function Verified() {
  const { fullName, verified, uin, proveUin, enrolled } = useFlow();
  const proven = (proveUin ?? "").trim();
  const ownId = enrolled && sameRegistration(proven, uin);
  const given = ownId ? (fullName.trim().split(/\s+/)[0] ?? "") : "";
  const title = given ? `It's you, ${given}` : "It's you";

  if (!verified || !proven) return <Navigate to="/prove/check" />;

  return (
    <Frame
      stepIndex={3}
      stepCount={proveStepCount}
      kicker="Verified"
      title={title}
      aside={
        <p>
          A service would get only this answer: the face matches the ID. You are not signed in. Clear this browser
          before the next person steps up.
        </p>
      }
    >
      <div className="success">
        <p>The server matched this face to ID {proven}.</p>
      </div>
      <ClearBrowser />
    </Frame>
  );
}
