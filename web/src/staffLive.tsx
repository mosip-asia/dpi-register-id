import { useEffect, useState } from "react";
import { deskSession, leaveStaffSession } from "./api";
import "./screens/staffDashboard.css";

export function StaffLiveBanner() {
  const [signedIn, setSignedIn] = useState<{ role: string; actor: string } | null>(null);

  useEffect(() => {
    let active = true;
    deskSession()
      .then((next) => {
        if (!active) return;
        const role = next.role.trim().toLowerCase();
        if (role !== "officer" && role !== "admin") {
          setSignedIn(null);
          return;
        }
        setSignedIn({ role, actor: next.actor.trim() });
      })
      .catch(() => {
        if (active) setSignedIn(null);
      });
    return () => {
      active = false;
    };
  }, []);

  if (!signedIn) return null;
  const title = signedIn.role === "admin" ? "Admin" : "Officer";
  const who = signedIn.actor ? `${title} signed in as ${signedIn.actor}.` : `${title} signed in.`;

  return (
    <div className="staff-live" role="status">
      <p>{who} This browser is shared. Sign out before the next person enrolls or proves.</p>
      <button type="button" onClick={() => void leaveStaffSession("/staff")}>
        Sign out
      </button>
    </div>
  );
}
