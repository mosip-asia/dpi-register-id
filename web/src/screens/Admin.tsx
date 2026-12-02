import { useEffect, useState } from "react";
import { Link } from "@tanstack/react-router";
import {
  addStaff,
  listChecks,
  listStaff,
  removeStaff,
  setStaffRole,
  type IdentityCheck,
  type StaffMember,
} from "../api";
import { CopyValue } from "../ui";
import {
  PageBar,
  ReasonField,
  StaffChrome,
  usePagedRows,
  StaffSignIn,
  emailOk,
  formatWhen,
  reasonOk,
  useStaffSession,
} from "./staffShared";

export function Admin() {
  const staff = useStaffSession("/admin");
  const [members, setMembers] = useState<StaffMember[]>([]);
  const [allChecks, setAllChecks] = useState<IdentityCheck[]>([]);
  const [listsLoaded, setListsLoaded] = useState(false);
  const [listsVersion, setListsVersion] = useState(0);
  const [staffName, setStaffName] = useState("");
  const [staffEmail, setStaffEmail] = useState("");
  const [staffRole, setStaffRolePick] = useState<"officer" | "admin">("officer");
  const [staffReason, setStaffReason] = useState("");
  const [issuedToken, setIssuedToken] = useState<string | null>(null);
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
            next[member.id] = member.role === "admin" ? "admin" : "officer";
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
    return (
      <StaffSignIn
        returnTo="/admin"
        title="Admin console"
        lede="Manage officers and review every identity check."
        checking={staff.checking}
        error={staff.error}
      />
    );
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
        <p>Ask an admin to grant the Keycloak realm role <code>admin</code> for your email.</p>
      </StaffChrome>
    );
  }

  const staffEmailInvalid = staffEmail.trim() !== "" && !emailOk(staffEmail);
  const addReady =
    staffName.trim() !== "" && emailOk(staffEmail) && reasonOk(staffReason) && staff.busy !== "add-staff";

  return (
    <StaffChrome
      title="Admin console"
      lede="Add staff who will sign in with Keycloak, and review global checks."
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
          New staff sign in with Keycloak using their email as the username. Give them the matching
          realm role <code>officer</code> or <code>admin</code> in Keycloak.
        </p>
        {issuedToken ? (
          <div className="panel">
            <strong>Fallback desk token</strong>
            <p>Copy this once if automation still needs a bearer token. Prefer Keycloak sign-in.</p>
            <div className="uin-row">
              <p className="token-value">{issuedToken}</p>
              <CopyValue value={issuedToken} />
            </div>
          </div>
        ) : null}
        <form
          onSubmit={(event) => {
            event.preventDefault();
            if (!addReady) return;
            void staff.run("add-staff", async () => {
              setIssuedToken(null);
              const created = await addStaff({
                name: staffName.trim(),
                email: staffEmail.trim(),
                role: staffRole,
                reason: staffReason.trim(),
              });
              if ("token" in created && typeof created.token === "string") {
                setIssuedToken(created.token);
              }
              setStaffName("");
              setStaffEmail("");
              setStaffRolePick("officer");
              setStaffReason("");
              setListsVersion((current) => current + 1);
            });
          }}
        >
          <div className="stack">
            <label htmlFor="staff-name">
              Name
              <input id="staff-name" value={staffName} onChange={(event) => setStaffName(event.target.value)} />
            </label>
            <label htmlFor="staff-email">
              Email
              <input
                id="staff-email"
                type="email"
                value={staffEmail}
                aria-invalid={staffEmailInvalid || undefined}
                onChange={(event) => setStaffEmail(event.target.value)}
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
          {staffEmailInvalid ? (
            <p className="note" role="alert">
              Enter an email address with a name, an @ sign, and a domain.
            </p>
          ) : null}
          <div className="actions">
            <button type="submit" className="primary" disabled={!addReady} aria-busy={staff.busy === "add-staff"}>
              Add staff
            </button>
          </div>
        </form>

        {!listsLoaded ? (
          <p className="status" role="status">
            Loading staff…
          </p>
        ) : members.length === 0 ? (
          <p>No staff yet.</p>
        ) : (
          <ul className="pick-list">
            {members.map((member) => {
              const rowReason = rowReasons[member.id] ?? "";
              const nextRole = rowRoles[member.id] ?? (member.role === "admin" ? "admin" : "officer");
              const rowBusy = staff.busy === `staff-${member.id}`;
              return (
                <li key={member.id}>
                  <p>
                    <strong>{member.name || "No name"}</strong>
                  </p>
                  <p>{member.email}</p>
                  <p>Role: {member.role}</p>
                  <form onSubmit={(event) => event.preventDefault()}>
                    <div className="stack">
                      <ReasonField
                        id={`staff-reason-${member.id}`}
                        value={rowReason}
                        onChange={(value) =>
                          setRowReasons((current) => ({ ...current, [member.id]: value }))
                        }
                      />
                      <label htmlFor={`staff-role-${member.id}`}>
                        Role
                        <select
                          id={`staff-role-${member.id}`}
                          value={nextRole}
                          onChange={(event) =>
                            setRowRoles((current) => ({
                              ...current,
                              [member.id]: event.target.value === "admin" ? "admin" : "officer",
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
                          void staff.run(`staff-${member.id}`, async () => {
                            await setStaffRole(member.id, {
                              role: nextRole,
                              reason: rowReason.trim(),
                            });
                            setRowReasons((current) => ({ ...current, [member.id]: "" }));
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
                          void staff.run(`staff-${member.id}`, async () => {
                            await removeStaff(member.id, rowReason.trim());
                            setRowReasons((current) => ({ ...current, [member.id]: "" }));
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
