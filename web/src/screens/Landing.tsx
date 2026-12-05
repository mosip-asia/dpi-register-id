import { Link } from "@tanstack/react-router";
import { enrollStepCount, Frame } from "../ui";

export function Landing() {
  return (
    <Frame
      stepIndex={1}
      stepCount={enrollStepCount}
      kicker="Start"
      title="Get your citizen ID from home"
      lede="This creates a sandbox citizen ID that you confirm with your face. You need a webcam or phone camera, an email address, and about 3 minutes."
    >
      <div className="paths">
        <article className="path">
          <h2>Create an ID</h2>
          <p>A webcam or phone camera, an email address, and about 3 minutes.</p>
          <Link to="/enroll/consent" className="primary">
            Start
          </Link>
        </article>
        <article className="path">
          <h2>My ID</h2>
          <p>See your ID and who checked it. Log in with your ID number and your face.</p>
          <Link to="/id" className="secondary">
            Open My ID
          </Link>
        </article>
      </div>
      <p className="path-extra">
        Try a face check: see how a service confirms an ID. <Link to="/prove/id">Check my face</Link>
      </p>
    </Frame>
  );
}
