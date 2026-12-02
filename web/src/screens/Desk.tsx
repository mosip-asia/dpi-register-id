import { type FormEvent, useEffect, useRef, useState } from "react";
import {
  deleteSavedFace,
  getCitizen,
  getCitizenChecks,
  listReports,
  markReportChecked,
  openReport,
  searchAudit,
  searchCitizens,
  setCitizenLock,
  setLoginDisabled,
  updateDemographics,
  type CitizenRecord,
  type CitizenReport,
  type CitizenSummary,
  type IdentityCheck,
} from "../api";
import {
  StaffChrome,
  StaffSignIn,
  PageBar,
  ReasonField,
  emailOk,
  usePagedRows,
  formatScore,
  formatWhen,
  reasonOk,
  useStaffSession,
  yesNo,
} from "./staffShared";

export function Desk() {
  const staff = useStaffSession("/desk");
  const [query, setQuery] = useState("");
  const [searched, setSearched] = useState(false);
  const [results, setResults] = useState<CitizenSummary[]>([]);
  const [person, setPerson] = useState<CitizenRecord | null>(null);
  const [checks, setChecks] = useState<IdentityCheck[]>([]);
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [demoReason, setDemoReason] = useState("");
  const [loginReason, setLoginReason] = useState("");
  const [lockReason, setLockReason] = useState("");
  const [faceReason, setFaceReason] = useState("");
  const [faceNote, setFaceNote] = useState<string | null>(null);

  const [auditUin, setAuditUin] = useState("");
  const [auditApp, setAuditApp] = useState("");
  const [auditSession, setAuditSession] = useState("");
  const [auditDate, setAuditDate] = useState("");
  const [auditSearched, setAuditSearched] = useState(false);
  const [auditRows, setAuditRows] = useState<IdentityCheck[]>([]);

  const [reports, setReports] = useState<CitizenReport[]>([]);
  const [reportsLoaded, setReportsLoaded] = useState(false);
  const [reportsVersion, setReportsVersion] = useState(0);
  const [reportReasons, setReportReasons] = useState<Record<string, string>>({});
  const [reportNotes, setReportNotes] = useState<Record<string, string>>({});
  const openedFromUrl = useRef(false);
  const checkPages = usePagedRows(checks);

  useEffect(() => {
    if (!staff.session) return;
    let active = true;
    setReportsLoaded(false);
    listReports()
      .then((rows) => {
        if (active) setReports(rows);
      })
      .catch((caught: unknown) => {
        if (active) staff.reject(caught);
      })
      .finally(() => {
        if (active) setReportsLoaded(true);
      });
    return () => {
      active = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [staff.session, reportsVersion]);

  useEffect(() => {
    if (!staff.session || openedFromUrl.current) return;
    const uin = new URLSearchParams(window.location.search).get("uin")?.trim() ?? "";
    if (!uin) return;
    openedFromUrl.current = true;
    void openPerson(uin);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [staff.session]);

  async function openPerson(uin: string) {
    await staff.run("person", async () => {
      setFaceNote(null);
      setAuditUin(uin);
      checkPages.setPage(0);
      const record = await getCitizen(uin);
      setPerson(record);
      setFullName(record.fullName);
      setEmail(record.email ?? "");
      setDemoReason("");
      setLoginReason("");
      setLockReason("");
      setFaceReason("");
      try {
        setChecks(await getCitizenChecks(uin));
      } catch (caught) {
        setChecks([]);
        throw caught;
      }
    });
  }

  if (!staff.session) {
    return (
      <StaffSignIn
        returnTo="/desk"
        title="Officer desk"
        lede="Search for a person, review checks, and act on citizen reports."
        checking={staff.checking}
        error={staff.error}
      />
    );
  }

  const emailInvalid = email.trim() !== "" && !emailOk(email);
  const demoReady = fullName.trim() !== "" && emailOk(email) && reasonOk(demoReason);

  return (
    <StaffChrome
      title="Officer desk"
      lede="Search or open a report, then work that one record."
      role={staff.normalizedRole}
      actor={staff.session.actor}
      error={staff.error}
      onSignOut={staff.signOut}
    >
      <div className="desk-layout">
        <div className="desk-side">
          <section className="desk-panel" aria-labelledby="find-heading">
            <h2 id="find-heading">Find a person</h2>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          void staff.run("search", async () => {
            setResults(await searchCitizens(query.trim()));
            setSearched(true);
          });
        }}
      >
        <div className="stack">
          <label htmlFor="citizen-search">
            Search
            <input
              id="citizen-search"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Name, email, or UIN"
            />
          </label>
        </div>
        <div className="actions">
          <button
            type="submit"
            className="primary"
            disabled={staff.busy === "search"}
            aria-busy={staff.busy === "search"}
          >
            Search
          </button>
        </div>
      </form>

      {searched && results.length === 0 ? <p>No one matched that search.</p> : null}
      {results.length > 0 ? (
        <ul className="pick-list">
          {results.map((item) => (
            <li key={item.uin}>
              <button
                type="button"
                className="pick"
                aria-current={person?.uin === item.uin ? "true" : undefined}
                onClick={() => void openPerson(item.uin)}
              >
                <span>{item.fullName || "No name"}</span>
                {item.email ? <span>{item.email}</span> : null}
                <span className="uin">{item.uin}</span>
              </button>
            </li>
          ))}
        </ul>
      ) : null}
      {staff.busy === "person" ? (
        <p className="status" role="status" aria-busy="true">
          Loading this person…
        </p>
      ) : null}

          </section>
        </div>
        <div className="desk-main">
      {person ? (
        <section className="desk-panel desk-case">
          <h2>{person.fullName || "Person"}</h2>
          <div className="facts">
            <p>
              <strong>Email</strong> <span>{person.email || "No email"}</span>
            </p>
            <p>
              <strong>UIN</strong> <span className="uin">{person.uin}</span>
            </p>
            <p>
              <strong>Login</strong>{" "}
              <span>{person.loginDisabled ? "Login off" : "Login allowed"}</span>
            </p>
            {person.locked === true || person.locked === false ? (
              <p>
                <strong>ID</strong> <span>{person.locked ? "Locked" : "Unlocked"}</span>
              </p>
            ) : null}
          </div>

          <h2>
            Checks <span className="desk-count">{checks.length}</span>
          </h2>
          {checks.length === 0 ? (
            <p>No identity checks for this person.</p>
          ) : (
            <>
            <div className="table-scroll">
              <table className="data">
                <thead>
                  <tr>
                    <th scope="col">When</th>
                    <th scope="col">Result</th>
                    <th scope="col">Liveness</th>
                    <th scope="col">Match</th>
                    <th scope="col">Liveness score</th>
                    <th scope="col">Match score</th>
                    <th scope="col">Network</th>
                    <th scope="col">Browser</th>
                    <th scope="col">Reason</th>
                  </tr>
                </thead>
                <tbody>
                  {checkPages.rows.map((check, index) => (
                    <tr key={check.checkId ?? `${check.when ?? "check"}-${checkPages.start + index}`}>
                      <td>{formatWhen(check.when)}</td>
                      <td>{check.result ?? ""}</td>
                      <td>{yesNo(check.livenessPassed)}</td>
                      <td>{yesNo(check.matchPassed)}</td>
                      <td>{formatScore(check.livenessScore)}</td>
                      <td>{formatScore(check.matchScore)}</td>
                      <td>{check.network ?? ""}</td>
                      <td>{check.browser ?? ""}</td>
                      <td>{check.reasonCode ?? ""}</td>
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

          {staff.canCorrect ? (
            <>
              <form
                onSubmit={(event) => {
                  event.preventDefault();
                  if (!demoReady || !person) return;
                  void staff.run("demographics", async () => {
                    const nextName = fullName.trim();
                    const nextEmail = email.trim();
                    await updateDemographics(person.uin, {
                      fullName: nextName,
                      email: nextEmail,
                      reason: demoReason.trim(),
                    });
                    setPerson({ ...person, fullName: nextName, email: nextEmail });
                    setFullName(nextName);
                    setEmail(nextEmail);
                    setDemoReason("");
                  });
                }}
              >
                <h2>Correct name and email</h2>
                <div className="stack">
                  <label htmlFor="citizen-name">
                    Full name
                    <input
                      id="citizen-name"
                      value={fullName}
                      onChange={(event) => setFullName(event.target.value)}
                    />
                  </label>
                  <label htmlFor="citizen-email">
                    Email
                    <input
                      id="citizen-email"
                      type="email"
                      value={email}
                      aria-invalid={emailInvalid || undefined}
                      onChange={(event) => setEmail(event.target.value)}
                    />
                  </label>
                  <ReasonField id="demo-reason" value={demoReason} onChange={setDemoReason} />
                </div>
                {emailInvalid ? (
                  <p className="note" role="alert">
                    Enter an email address with a name, an @ sign, and a domain.
                  </p>
                ) : null}
                <div className="actions">
                  <button
                    type="submit"
                    className="primary"
                    disabled={!demoReady || staff.busy === "demographics"}
                    aria-busy={staff.busy === "demographics"}
                  >
                    Save name and email
                  </button>
                </div>
              </form>

              <form
                onSubmit={(event) => {
                  event.preventDefault();
                  if (!reasonOk(loginReason) || !person) return;
                  void staff.run("login", async () => {
                    const disabled = !person.loginDisabled;
                    await setLoginDisabled(person.uin, {
                      disabled,
                      reason: loginReason.trim(),
                    });
                    setPerson({ ...person, loginDisabled: disabled });
                    setLoginReason("");
                  });
                }}
              >
                <h2>Login</h2>
                <div className="stack">
                  <ReasonField id="login-reason" value={loginReason} onChange={setLoginReason} />
                </div>
                <div className="actions">
                  <button
                    type="submit"
                    className="primary"
                    disabled={!reasonOk(loginReason) || staff.busy === "login"}
                    aria-busy={staff.busy === "login"}
                  >
                    {person.loginDisabled ? "Turn login on" : "Turn login off"}
                  </button>
                </div>
              </form>

              <form onSubmit={(event: FormEvent) => event.preventDefault()}>
                <h2>ID lock</h2>
                <div className="stack">
                  <ReasonField id="lock-reason" value={lockReason} onChange={setLockReason} />
                </div>
                <div className="actions">
                  <button
                    type="button"
                    className="primary"
                    disabled={
                      !reasonOk(lockReason) || staff.busy === "lock" || staff.busy === "unlock"
                    }
                    aria-busy={staff.busy === "lock"}
                    onClick={() =>
                      void staff.run("lock", async () => {
                        const saved = await setCitizenLock(person.uin, {
                          locked: true,
                          reason: lockReason.trim(),
                        });
                        setPerson({ ...person, locked: saved.locked });
                        setLockReason("");
                      })
                    }
                  >
                    Lock ID
                  </button>
                  <button
                    type="button"
                    className="secondary"
                    disabled={
                      !reasonOk(lockReason) || staff.busy === "lock" || staff.busy === "unlock"
                    }
                    aria-busy={staff.busy === "unlock"}
                    onClick={() =>
                      void staff.run("unlock", async () => {
                        const saved = await setCitizenLock(person.uin, {
                          locked: false,
                          reason: lockReason.trim(),
                        });
                        setPerson({ ...person, locked: saved.locked });
                        setLockReason("");
                      })
                    }
                  >
                    Unlock ID
                  </button>
                </div>
              </form>
            </>
          ) : null}

          {staff.canManage ? (
            <form
              onSubmit={(event) => {
                event.preventDefault();
                if (!reasonOk(faceReason) || !person) return;
                void staff.run("face", async () => {
                  await deleteSavedFace(person.uin, faceReason.trim());
                  setFaceReason("");
                  setFaceNote("The saved face was removed.");
                });
              }}
            >
              <h2>Remove saved face</h2>
              {faceNote ? <p className="callout">{faceNote}</p> : null}
              <div className="stack">
                <ReasonField id="face-reason" value={faceReason} onChange={setFaceReason} />
              </div>
              <div className="actions">
                <button
                  type="submit"
                  className="secondary"
                  disabled={!reasonOk(faceReason) || staff.busy === "face"}
                  aria-busy={staff.busy === "face"}
                >
                  Remove saved face
                </button>
              </div>
            </form>
          ) : null}
        </section>
      ) : (
        <section className="desk-panel desk-empty">
          <h2>No case open</h2>
          <p>Search for a name, email, or registration number. A report can open that person here.</p>
        </section>
      )}

      <section className="desk-panel">
        <h2>Activity log</h2>
        <form
          onSubmit={(event) => {
            event.preventDefault();
            const date = auditDate.trim();
            if (date !== "" && !/^\d{4}-\d{2}-\d{2}$/.test(date)) return;
            void staff.run("audit", async () => {
              setAuditRows(
                await searchAudit({
                  uin: auditUin,
                  appCode: auditApp,
                  sessionId: auditSession,
                  date,
                }),
              );
              setAuditSearched(true);
            });
          }}
        >
          <div className="stack">
            <label htmlFor="audit-uin">
              UIN
              <input id="audit-uin" value={auditUin} onChange={(event) => setAuditUin(event.target.value)} />
            </label>
            <label htmlFor="audit-app">
              Application code
              <input id="audit-app" value={auditApp} onChange={(event) => setAuditApp(event.target.value)} />
            </label>
            <label htmlFor="audit-session">
              Session id
              <input
                id="audit-session"
                value={auditSession}
                spellCheck={false}
                onChange={(event) => setAuditSession(event.target.value)}
              />
            </label>
            <label htmlFor="audit-date">
              Date (YYYY-MM-DD)
              <input
                id="audit-date"
                type="date"
                value={auditDate}
                onChange={(event) => setAuditDate(event.target.value)}
              />
            </label>
          </div>
          <div className="actions">
            <button
              type="submit"
              className="primary"
              disabled={staff.busy === "audit"}
              aria-busy={staff.busy === "audit"}
            >
              Search
            </button>
          </div>
        </form>
        {auditSearched && auditRows.length === 0 ? <p>No activity matched that search.</p> : null}
        {auditRows.length > 0 ? (
          <div className="table-scroll">
            <table className="data">
              <thead>
                <tr>
                  <th scope="col">When</th>
                  <th scope="col">Event</th>
                  <th scope="col">Result</th>
                  <th scope="col">UIN</th>
                  <th scope="col">Reason</th>
                  <th scope="col">Note</th>
                  <th scope="col">Source</th>
                </tr>
              </thead>
              <tbody>
                {auditRows.map((row, index) => (
                  <tr key={row.eventId ?? row.checkId ?? `${row.uin ?? "row"}-${row.when ?? index}`}>
                    <td>{formatWhen(row.when)}</td>
                    <td>{row.event || row.kind || ""}</td>
                    <td>{row.result ?? ""}</td>
                    <td className="uin">{row.uin ?? ""}</td>
                    <td>{row.reasonCode ?? ""}</td>
                    <td>{row.officerText || row.message || ""}</td>
                    <td>{row.source || row.network || ""}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
      </section>

        </div>
      <section className="desk-panel desk-queue">
        <h2>
          Reports <span className="desk-count">{reportsLoaded ? reports.length : "…"}</span>
        </h2>
        {!reportsLoaded ? (
          <p className="status" role="status">
            Loading reports…
          </p>
        ) : reports.length === 0 ? (
          <p>No reports.</p>
        ) : (
          <ul className="pick-list">
            {reports.map((report) => {
              const reason = reportReasons[report.checkId] ?? "";
              const openBusy = staff.busy === `report-open-${report.checkId}`;
              const checkBusy = staff.busy === `report-check-${report.checkId}`;
              return (
                <li key={report.checkId}>
                  <div className="facts">
                    <p>
                      <strong>When</strong> <span>{formatWhen(report.when)}</span>
                    </p>
                    {report.uin ? (
                      <p>
                        <strong>UIN</strong> <span className="uin">{report.uin}</span>
                      </p>
                    ) : null}
                    {report.event ? (
                      <p>
                        <strong>Event</strong> <span>{report.event}</span>
                      </p>
                    ) : null}
                    {report.result ? (
                      <p>
                        <strong>Result</strong> <span>{report.result}</span>
                      </p>
                    ) : null}
                    {report.message ? (
                      <p>
                        <strong>Message</strong> <span>{report.message}</span>
                      </p>
                    ) : null}
                    {report.status ? (
                      <p>
                        <strong>Status</strong> <span>{report.status}</span>
                      </p>
                    ) : null}
                  </div>
                  {reportNotes[report.checkId] ? (
                    <p className="callout">{reportNotes[report.checkId]}</p>
                  ) : null}
                  <div className="actions">
                    {report.uin ? (
                      <button
                        type="button"
                        className="secondary"
                        onClick={() => void openPerson(report.uin as string)}
                      >
                        Show this person
                      </button>
                    ) : null}
                    <button
                      type="button"
                      className="secondary"
                      disabled={openBusy || checkBusy}
                      aria-busy={openBusy}
                      onClick={() =>
                        void staff.run(`report-open-${report.checkId}`, async () => {
                          const opened = await openReport(report.checkId);
                          setReportNotes((current) => ({
                            ...current,
                            [report.checkId]: opened.status ?? "Opened.",
                          }));
                          setReportsVersion((current) => current + 1);
                        })
                      }
                    >
                      Open
                    </button>
                  </div>
                  <form
                    onSubmit={(event) => {
                      event.preventDefault();
                      if (!reasonOk(reason)) return;
                      void staff.run(`report-check-${report.checkId}`, async () => {
                        const checked = await markReportChecked(report.checkId, reason.trim());
                        setReportReasons((current) => ({ ...current, [report.checkId]: "" }));
                        setReportNotes((current) => ({
                          ...current,
                          [report.checkId]: checked.status ?? "Marked checked.",
                        }));
                        setReportsVersion((current) => current + 1);
                      });
                    }}
                  >
                    <div className="stack">
                      <ReasonField
                        id={`report-reason-${report.checkId}`}
                        value={reason}
                        onChange={(value) =>
                          setReportReasons((current) => ({ ...current, [report.checkId]: value }))
                        }
                      />
                    </div>
                    <div className="actions">
                      <button
                        type="submit"
                        className="primary"
                        disabled={!reasonOk(reason) || openBusy || checkBusy}
                        aria-busy={checkBusy}
                      >
                        Mark checked
                      </button>
                    </div>
                  </form>
                </li>
              );
            })}
          </ul>
        )}
      </section>
      </div>
    </StaffChrome>
  );
}
