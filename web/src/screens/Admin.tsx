import { useEffect, useState } from "react";
import { Link, Navigate } from "@tanstack/react-router";
import {
  giveStaffRole,
  listChecks,
  listStaff,
  removeStaff,
  setStaffRole,
  type IdentityCheck,
  type StaffMember,
} from "../api";
import {
  PageBar,
  ReasonField,
  StaffChrome,
  usePagedRows,
  formatWhen,
  reasonOk,
  useStaffSession,
} from "./staffShared";

export function Admin() {
  const staff = useStaffSession();
  const [members, setMembers] = useState<StaffMember[]>([]);
  const [allChecks, setAllChecks] = useState<IdentityCheck[]>([]);
  const [listsLoaded, setListsLoaded] = useState(false);
  const [listsVersion, setListsVersion] = useState(0);
  const [staffUin, setStaffUin] = useState("");
  const [staffRole, setStaffRolePick] = useState<"officer" | "admin">("officer");
  const [staffReason, setStaffReason] = useState("");
  const [rowReasons, setRowReasons] = useState<Record<string, string>>({});
  const [rowRoles, setRowRoles] = useState<Record<string, "officer" | "admin">>({});
  const checkPages = usePagedRows(allChecks);

  useEffect(() => {
    if (!staff.session || !staff.canManage) return;
    let active = true;
    setListsLoaded(false);
    Promise.all([listStaff(), listChecks()])
      .then(([nextMembers, rows]) => {
        if (!active) return;
        setMembers(nextMembers);
        setAllChecks(rows);
        setRowRoles((current) => {
          const next = { ...current };
          for (const member of nextMembers) {
            next[member.uin] = member.role === "admin" ? "admin" : "officer";
          }
          return next;
        });
      })
      .catch((caught: unknown) => {
        if (active) staff.reject(caught);
      })
      .finally(() => {
        if (active) setListsLoaded(true);
      });
    return () => {
      active = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [staff.session, staff.canManage, listsVersion]);

  if (!staff.session) {
    if (staff.checking) {
      return (
        <p className="status" role="status">
          Checking access…
        </p>
      );
    }
    return <Navigate to="/staff" replace />;
  }

  if (!staff.canManage) {
    return (
      <StaffChrome
        title="Admin console"
        lede="This page is for admins."
        role={staff.normalizedRole}
        actor={staff.session.actor}
        error={staff.error || "Your Keycloak account needs the admin role."}
        onSignOut={staff.signOut}
        aside={
          <p>
            Citizen work stays on the <Link to="/desk">officer desk</Link>.
          </p>
        }
      >
        <p>Ask an admin to give your ID number the <code>admin</code> role.</p>
      </StaffChrome>
    );
  }

  const uinInvalid = staffUin.trim() !== "" && !/^\d{6,32}$/.test(staffUin.trim());
  const addReady =
    /^\d{6,32}$/.test(staffUin.trim()) && reasonOk(staffReason) && staff.busy !== "add-staff";
  const self = staff.session.actor;

  return (
    <StaffChrome
      title="Admin console"
      lede="Give officer or admin roles by ID number, and review all checks."
      role={staff.normalizedRole}
      actor={staff.session.actor}
      error={staff.error}
      onSignOut={staff.signOut}
      aside={
        <p>
          Day-to-day citizen work is on the <Link to="/desk">officer desk</Link>.
        </p>
      }
    >
      <div className="admin-board">
      <section className="desk-panel">
        <h2>Staff</h2>
        <p>
          Staff are citizens with a role. Type their ID number and pick a role. They then log in on
          the Staff page with their ID number and face. They must have registered first.
        </p>
        <form
          onSubmit={(event) => {
            event.preventDefault();
            if (!addReady) return;
            void staff.run("add-staff", async () => {
              await giveStaffRole({ uin: staffUin.trim(), role: staffRole, reason: staffReason.trim() });
              setStaffUin("");
              setStaffRolePick("officer");
              setStaffReason("");
              setListsVersion((current) => current + 1);
            });
          }}
        >
          <div className="stack">
            <label htmlFor="staff-uin">
              ID number
              <input
                id="staff-uin"
                inputMode="numeric"
                autoComplete="off"
                value={staffUin}
                aria-invalid={uinInvalid || undefined}
                onChange={(event) => setStaffUin(event.target.value)}
              />
            </label>
            <label htmlFor="staff-role">
              Role
              <select
                id="staff-role"
                value={staffRole}
                onChange={(event) => setStaffRolePick(event.target.value === "admin" ? "admin" : "officer")}
              >
                <option value="officer">officer</option>
                <option value="admin">admin</option>
              </select>
            </label>
            <ReasonField id="staff-add-reason" value={staffReason} onChange={setStaffReason} />
          </div>
          {uinInvalid ? (
            <p className="note" role="alert">
              Type the ID number with digits only.
            </p>
          ) : null}
          <div className="actions">
            <button type="submit" className="primary" disabled={!addReady} aria-busy={staff.busy === "add-staff"}>
              Give role
            </button>
          </div>
        </form>

        {!listsLoaded ? (
          <p className="status" role="status">
            Loading staff…
          </p>
        ) : members.length === 0 ? (
          <p>No officers or admins yet.</p>
        ) : (
          <ul className="pick-list">
            {members.map((member) => {
              const rowReason = rowReasons[member.uin] ?? "";
              const nextRole = rowRoles[member.uin] ?? (member.role === "admin" ? "admin" : "officer");
              const rowBusy = staff.busy === `staff-${member.uin}`;
              if (member.uin === self) {
                return (
                  <li key={member.uin}>
                    <p>
                      <strong>{member.name || "No name"}</strong> (you)
                    </p>
                    <p className="uin">{member.uin}</p>
                    <p>Role: {member.role}. Another admin can change your own role.</p>
                  </li>
                );
              }
              return (
                <li key={member.uin}>
                  <p>
                    <strong>{member.name || "No name"}</strong>
                    {member.uin === self ? " (you)" : ""}
                  </p>
                  <p className="uin">{member.uin}</p>
                  <p>Role: {member.role}</p>
                  <form onSubmit={(event) => event.preventDefault()}>
                    <div className="stack">
                      <ReasonField
                        id={`staff-reason-${member.uin}`}
                        value={rowReason}
                        onChange={(value) =>
                          setRowReasons((current) => ({ ...current, [member.uin]: value }))
                        }
                      />
                      <label htmlFor={`staff-role-${member.uin}`}>
                        Role
                        <select
                          id={`staff-role-${member.uin}`}
                          value={nextRole}
                          onChange={(event) =>
                            setRowRoles((current) => ({
                              ...current,
                              [member.uin]: event.target.value === "admin" ? "admin" : "officer",
                            }))
                          }
                        >
                          <option value="officer">officer</option>
                          <option value="admin">admin</option>
                        </select>
                      </label>
                    </div>
                    <div className="actions">
                      <button
                        type="button"
                        className="secondary"
                        disabled={!reasonOk(rowReason) || rowBusy || nextRole === member.role}
                        aria-busy={rowBusy}
                        onClick={() =>
                          void staff.run(`staff-${member.uin}`, async () => {
                            await setStaffRole(member.uin, {
                              role: nextRole,
                              reason: rowReason.trim(),
                            });
                            setRowReasons((current) => ({ ...current, [member.uin]: "" }));
                            setListsVersion((current) => current + 1);
                          })
                        }
                      >
                        Save role
                      </button>
                      <button
                        type="button"
                        className="secondary"
                        disabled={!reasonOk(rowReason) || rowBusy}
                        aria-busy={rowBusy}
                        onClick={() =>
                          void staff.run(`staff-${member.uin}`, async () => {
                            await removeStaff(member.uin, rowReason.trim());
                            setRowReasons((current) => ({ ...current, [member.uin]: "" }));
                            setListsVersion((current) => current + 1);
                          })
                        }
                      >
                        Remove
                      </button>
                    </div>
                  </form>
                </li>
              );
            })}
          </ul>
        )}
      </section>

      <section className="desk-panel">
        <h2>
          All checks <span className="desk-count">{listsLoaded ? allChecks.length : "…"}</span>
        </h2>
        {!listsLoaded ? (
          <p className="status" role="status">
            Loading checks…
          </p>
        ) : allChecks.length === 0 ? (
          <p>No checks yet.</p>
        ) : (
          <>
          <div className="table-scroll">
            <table className="data">
              <thead>
                <tr>
                  <th scope="col">UIN</th>
                  <th scope="col">When</th>
                  <th scope="col">Result</th>
                  <th scope="col">Reason</th>
                  <th scope="col">Network</th>
                  <th scope="col">Person</th>
                </tr>
              </thead>
              <tbody>
                {checkPages.rows.map((check, index) => (
                  <tr key={check.checkId ?? `${check.uin ?? "uin"}-${check.when ?? index}`}>
                    <td className="uin">{check.uin ?? ""}</td>
                    <td>{formatWhen(check.when)}</td>
                    <td>{check.result ?? ""}</td>
                    <td>{check.reasonCode ?? ""}</td>
                    <td>{check.network ?? ""}</td>
                    <td>
                      {check.uin ? (
                        <a className="quiet" href={`/desk?uin=${encodeURIComponent(check.uin)}`}>
                          Open on desk
                        </a>
                      ) : null}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <PageBar
            page={checkPages.page}
            pages={checkPages.pages}
            total={checkPages.total}
            start={checkPages.start}
            count={checkPages.rows.length}
            onPage={checkPages.setPage}
          />
          </>
        )}
      </section>
      </div>
    </StaffChrome>
  );
}
