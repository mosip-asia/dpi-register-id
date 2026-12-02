import { Link } from "@tanstack/react-router";
import { activityToken } from "../api";
import { IdCard } from "../IdCard";
import { useFlow } from "../flow";
import { ClearBrowser, CopyValue, Frame, UpdateDetailsControl } from "../ui";

export function MyId() {
  const { fullName, dateOfBirth, uin, recordStatus } = useFlow();

  return (
    <Frame title="My ID">
      {uin ? (
        <div className="stack">
          <div className="uin-row">
            <p className="uin">{uin}</p>
            <CopyValue value={uin} />
          </div>
          <IdCard uin={uin} fullName={fullName} dateOfBirth={dateOfBirth} />
        </div>
      ) : (
        <div className="panel">
          <p>No ID yet</p>
        </div>
      )}
      <ClearBrowser />
      {recordStatus ? <p>Record status: {recordStatus}</p> : null}
      <p>A face check is a match only when the server says so.</p>
      <p>This page does not hold a login token.</p>
      <div className="actions">
        {uin ? (
          <Link to="/prove" className="primary">
            Use this ID
          </Link>
        ) : (
          <Link to="/enroll/consent" className="primary">
            Start enrollment
          </Link>
        )}
        <UpdateDetailsControl />
        {activityToken() ? (
          <Link to="/id/activity" className="secondary">
            My activity
          </Link>
        ) : null}
      </div>
    </Frame>
  );
}
