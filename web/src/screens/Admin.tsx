import { useEffect, useState } from "react";
import { Link, Navigate } from "@tanstack/react-router";
import {
  giveStaffRole,
  listChecks,
  listStaff,
  removeStaff,
  searchPeople,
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

type Run = (key: string, work: () => Promise<void>) => Promise<unknown> | void;

/** One person: their role now, and buttons to give officer, give admin, or remove the role. */
function PersonCard({
  person,
  self,
  busy,
  run,
  onChanged,
}: {
  person: StaffMember;
  self: boolean;
  busy: string | null | undefined;
  run: Run;
  onChanged: () => void;
}) {
  const [reason, setReason] = useState("");
  const key = `staff-${person.uin}`;
  const rowBusy = busy === key;
  const ready = reasonOk(reason) && !rowBusy;
  const roleText = person.role || "none (citizen)";

  function change(role: "officer" | "admin" | null) {
    void run(key, async () => {
      if (role) await giveStaffRole({ uin: person.uin, role, reason: reason.trim() });
      else await removeStaff(person.uin, reason.trim());
      setReason("");
      onChanged();
    });
  }

  return (
    <li>
      <p>
        <strong>{person.name || "No name"}</strong>
        {self ? " (you)" : ""}
      </p>
      <p className="uin">{person.uin}</p>
      <p>Role: {roleText}</p>
      {self ? (
        <p>You cannot change your own role. Another admin can.</p>
      ) : (
        <form onSubmit={(event) => event.preventDefault()}>
          <ReasonField id={`staff-reason-${person.uin}`} value={reason} onChange={setReason} />
          <div className="actions">
            <button
              type="button"
              className="secondary"
              disabled={!ready || person.role === "officer"}
              aria-busy={rowBusy}
              onClick={() => change("officer")}
            >
              Make officer
            </button>
            <button
              type="button"
              className="secondary"
              disabled={!ready || person.role === "admin"}
              aria-busy={rowBusy}
              onClick={() => change("admin")}
            >
              Make admin
            </button>
            <button
              type="button"
              className="secondary"
              disabled={!ready || !person.role}
              aria-busy={rowBusy}
              onClick={() => change(null)}
            >
              Remove role
            </button>
          </div>
        </form>
      )}
    </li>
  );
}

export function Admin() {
  const staff = useStaffSession();
  const [members, setMembers] = useState<StaffMember[]>([]);
  const [allChecks, setAllChecks] = useState<IdentityCheck[]>([]);
  const [listsLoaded, setListsLoaded] = useState(false);
  const [listsVersion, setListsVersion] = useState(0);
  const [query, setQuery] = useState("");
  const [searched, setSearched] = useState("");
  const [found, setFound] = useState<StaffMember[] | null>(null);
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

  function search(text: string) {
    void staff.run("search", async () => {
      setFound(await searchPeople(text));
      setSearched(text);
    });
  }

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

  const self = staff.session.actor;
  const searchReady = query.trim().length >= 2 && staff.busy !== "search";
  const refresh = () => {
    setListsVersion((current) => current + 1);
    if (searched) search(searched);
  };

  return (
    <StaffChrome
      title="Admin console"
      lede="Find a person, give or remove their officer or admin role, and review all checks."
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
          Staff are citizens with a role. Find the person by name or ID number, then give or remove
          their role. They log in on the Staff page with their ID number and face.
        </p>
        <form
          onSubmit={(event) => {
            event.preventDefault();
            if (searchReady) search(query.trim());
          }}
        >
          <label htmlFor="staff-search">
            Name or ID number
            <input
              id="staff-search"
              autoComplete="off"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
            />
          </label>
          <div className="actions">
            <button type="submit" className="primary" disabled={!searchReady} aria-busy={staff.busy === "search"}>
              Search
            </button>
          </div>
        </form>
        {found !== null ? (
          found.length === 0 ? (
            <p className="note" role="status">
              No one found for "{searched}". The person must register first. People who registered
              before ID + face login have no login yet.
            </p>
          ) : (
            <ul className="pick-list">
              {found.map((person) => (
                <PersonCard
                  key={`found-${person.uin}`}
                  person={person}
                  self={person.uin === self}
                  busy={staff.busy}
                  run={staff.run}
                  onChanged={refresh}
                />
              ))}
            </ul>
          )
        ) : null}

        <h3>Officers and admins now</h3>
        {!listsLoaded ? (
          <p className="status" role="status">
            Loading staff…
          </p>
        ) : members.length === 0 ? (
          <p>No officers or admins yet.</p>
        ) : (
          <ul className="pick-list">
            {members.map((person) => (
              <PersonCard
                key={`staff-${person.uin}-${person.role}`}
                person={person}
                self={person.uin === self}
                busy={staff.busy}
                run={staff.run}
                onChanged={refresh}
              />
            ))}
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
