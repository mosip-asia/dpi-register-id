import { Link } from "@tanstack/react-router";
import { useFlow } from "../flow";
import { ClearBrowser, Frame, proveStepCount } from "../ui";

export function Unmatched() {
  const { lastMessage, attemptsLeft } = useFlow();

  return (
    <Frame
      stepIndex={3}
      stepCount={proveStepCount}
      kicker="Unmatched"
      title="This face did not match the ID"
      lede="You can try again while attempts remain."
    >
      <p>{lastMessage ?? "No face check has been sent from this browser."}</p>
      <p>Attempts left: {attemptsLeft}</p>
      {attemptsLeft > 0 ? null : (
        <p className="callout" role="status">
          No attempts left. An officer can review the application.
        </p>
      )}
      {attemptsLeft > 0 ? null : <ClearBrowser />}
      <div className="actions">
        {attemptsLeft > 0 ? (
          <Link to="/prove/check" className="primary">
            Try again
          </Link>
        ) : null}
        <Link to="/enroll/help" className="secondary">
          Get help
        </Link>
      </div>
      {attemptsLeft > 0 ? <ClearBrowser priority="secondary" /> : null}
    </Frame>
  );
}
