import { useNavigate } from "@tanstack/react-router";
import { useFlow } from "../flow";
import { enrollStepCount, Frame } from "../ui";

export function Consent() {
  const navigate = useNavigate();
  const { consentAccepted, researchOptIn, update } = useFlow();

  return (
    <Frame
      stepIndex={2}
      stepCount={enrollStepCount}
      kicker="Consent"
      title="Before you enrol"
      lede="To create your ID, we need your information and a scan of your face."
    >
      <div className="stack">
        <div className="panel">
          <strong>What we collect</strong>
          <p>
            Your name, date of birth, gender, email, phone number, reference ID number and address. We also take a
            face photo and make a face signature from your scan.
          </p>
        </div>
        <div className="panel">
          <strong>Why</strong>
          <p>
            To create your ID, and to check that it is you when you use it. A new scan is compared with your saved
            face signature on the server.
          </p>
        </div>
        <div className="panel">
          <strong>Who sees it</strong>
          <p>
            Your information, photo and face signature are stored in the MOSIP ID Repository. Authorised officers can
            see your details to help you.
          </p>
        </div>
        <div className="panel">
          <strong>How long</strong>
          <p>We keep them while your ID is active in this sandbox.</p>
        </div>
        <fieldset className="agreements">
        <legend>Agreement</legend>
        <label className="check">
          <input
            type="checkbox"
            checked={consentAccepted}
            aria-required="true"
            onChange={(event) => update({ consentAccepted: event.target.checked })}
          />
          I agree to the use of my information and face photo to create and check my ID. (required)
        </label>
        <label className="check">
          <input
            type="checkbox"
            checked={researchOptIn}
            onChange={(event) => update({ researchOptIn: event.target.checked })}
          />
          You may use my photo for research. This is optional.
        </label>
        </fieldset>
      </div>
      <div className="actions">
        <button
          type="button"
          className="primary"
          disabled={!consentAccepted}
          onClick={() => navigate({ to: "/enroll/details" })}
        >
          I agree, continue
        </button>
      </div>
    </Frame>
  );
}
