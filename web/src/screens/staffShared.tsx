import { type ReactNode, useEffect, useRef, useState } from "react";
import { Navigate, useSearch } from "@tanstack/react-router";
import { ApiError, deskLoginUrl, deskSession, leaveStaffSession } from "../api";
import { Frame } from "../ui";
import "./staffDashboard.css";

export const REASON_MIN = 3;
export const CHECK_PAGE_SIZE = 10;

export function usePagedRows<T>(rows: T[]) {
  const [page, setPage] = useState(0);
  const pages = Math.max(1, Math.ceil(rows.length / CHECK_PAGE_SIZE));
  const current = Math.min(page, pages - 1);
  const start = current * CHECK_PAGE_SIZE;
  return {
    rows: rows.slice(start, start + CHECK_PAGE_SIZE),
    page: current,
    pages,
    total: rows.length,
    start,
    setPage,
  };
}

export function PageBar({
  page,
  pages,
  total,
  start,
  count,
  onPage,
}: {
  page: number;
  pages: number;
  total: number;
  start: number;
  count: number;
  onPage: (page: number) => void;
}) {
  if (total === 0 || pages <= 1) return null;
  const from = start + 1;
  const to = start + count;
  return (
    <nav className="page-bar" aria-label="Check pages">
      <button type="button" className="quiet" disabled={page === 0} onClick={() => onPage(page - 1)}>
        Previous
      </button>
      <p>
        {from}-{to} of {total}
      </p>
      <button
        type="button"
        className="quiet"
        disabled={page >= pages - 1}
        onClick={() => onPage(page + 1)}
      >
        Next
      </button>
    </nav>
  );
}

const STAFF_NOTICES = {
  expired: "That sign-in expired. Start again from this page.",
  role: "This account needs the officer or admin role in Keycloak.",
  failed: "Sign-in could not be completed. Start again from this page.",
} as const;

export type StaffNotice = keyof typeof STAFF_NOTICES;

export function staffNotice(value: unknown): StaffNotice | undefined {
  if (value === "expired" || value === "role" || value === "failed") return value;
  return undefined;
}

export function reasonOk(value: string) {
  return value.trim().length >= REASON_MIN;
}

export function emailOk(value: string) {
  return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value.trim());
}

export function errorMessage(caught: unknown) {
  if (caught instanceof ApiError) return caught.message;
  if (caught instanceof Error && caught.message) return caught.message;
  return "The request failed.";
}

export function formatWhen(when: number | undefined) {
  if (when == null || !Number.isFinite(when)) return "";
  const ms = Math.abs(when) < 1e12 ? when * 1000 : when;
  const date = new Date(ms);
  if (Number.isNaN(date.getTime())) return "";
  return new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(date);
}

export function formatScore(value: number | null | undefined) {
  if (value == null || Number.isNaN(value)) return "";
  return new Intl.NumberFormat(undefined, { maximumFractionDigits: 3 }).format(value);
}

export function yesNo(value: boolean | undefined) {
  if (value === true) return "Yes";
  if (value === false) return "No";
  return "";
}

export function ReasonField({
  id,
  value,
  onChange,
}: {
  id: string;
  value: string;
  onChange: (value: string) => void;
}) {
  const short = value.trim() !== "" && !reasonOk(value);
  return (
    <label className="block" htmlFor={id}>
      Reason
      <textarea
        id={id}
        value={value}
        required
        minLength={REASON_MIN}
        aria-invalid={short || undefined}
        onChange={(event) => onChange(event.target.value)}
      />
    </label>
  );
}

export type StaffSession = {
  role: string;
  actor: string;
};

export function useStaffSession() {
  const [session, setSession] = useState<StaffSession | null>(null);
  const [checking, setChecking] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const flight = useRef<string | null>(null);

  const normalizedRole = (session?.role ?? "").trim().toLowerCase();
  const canCorrect = normalizedRole === "officer" || normalizedRole === "admin";
  const canManage = normalizedRole === "admin";

  function reject(caught: unknown) {
    if (caught instanceof ApiError && caught.status === 401) {
      setSession(null);
      setError("Sign in with Keycloak to continue.");
      return;
    }
    if (caught instanceof ApiError && caught.status === 403) {
      setError("This account cannot open this page.");
      return;
    }
    setError(errorMessage(caught));
  }

  useEffect(() => {
    let active = true;
    setChecking(true);
    deskSession()
      .then((next) => {
        if (!active) return;
        setSession({
          role: next.role.trim().toLowerCase(),
          actor: next.actor.trim(),
        });
        setError(null);
      })
      .catch((caught: unknown) => {
        if (!active) return;
        setSession(null);
        if (caught instanceof ApiError && caught.status === 401) {
          setError(null);
          return;
        }
        reject(caught);
      })
      .finally(() => {
        if (active) setChecking(false);
      });
    return () => {
      active = false;
    };
  }, []);

  async function run(key: string, task: () => Promise<void>) {
    if (flight.current) return;
    flight.current = key;
    setBusy(key);
    setError(null);
    try {
      await task();
    } catch (caught) {
      reject(caught);
    } finally {
      if (flight.current === key) flight.current = null;
      setBusy(null);
    }
  }

  function signOut() {
    setError(null);
    void leaveStaffSession("/staff");
  }

  return {
    session,
    checking,
    error,
    setError,
    busy,
    run,
    reject,
    signOut,
    normalizedRole,
    canCorrect,
    canManage,
  };
}

export function StaffSignIn({
  title,
  lede,
  checking,
  error,
}: {
  title: string;
  lede: string;
  checking: boolean;
  error: string | null;
}) {
  return (
    <Frame wide title={title} lede={lede}>
      {checking ? (
        <p className="status" role="status">
          Checking access…
        </p>
      ) : (
        <>
          {error ? (
            <p className="note" role="alert">
              {error}
            </p>
          ) : null}
          <p>
            Sign in with your Keycloak username (preferably your email) and password. You stay on the
            institute login page until Keycloak sends you back here.
          </p>
          <div className="actions">
            <a className="primary" href={deskLoginUrl()}>
              Continue to Keycloak
            </a>
          </div>
        </>
      )}
    </Frame>
  );
}

export function StaffChrome({
  role,
  actor,
  error,
  onSignOut,
  children,
  title,
  lede,
  aside,
}: {
  role: string;
  actor: string;
  error: string | null;
  onSignOut: () => void;
  children: ReactNode;
  title: string;
  lede: string;
  aside?: ReactNode;
}) {
  return (
    <div className="desk-shell">
      <header className="desk-top">
        <div>
          <h1>{title}</h1>
          {lede ? <p className="desk-lede">{lede}</p> : null}
          {aside ? <div className="desk-aside">{aside}</div> : null}
        </div>
        <div className="desk-tools">
          <p className="role-chip">{role}</p>
          {actor ? <p className="staff-actor">{actor}</p> : null}
          <button type="button" className="quiet" onClick={() => void onSignOut()}>
            Sign out
          </button>
        </div>
      </header>
      {error ? (
        <p className="note" role="alert">
          {error}
        </p>
      ) : null}
      {children}
    </div>
  );
}

export function StaffGate() {
  const { notice } = useSearch({ from: "/staff" });
  const staff = useStaffSession();
  if (staff.session) {
    return <Navigate to={staff.canManage ? "/admin" : "/desk"} replace />;
  }
  return (
    <StaffSignIn
      title="Staff"
      lede="Sign in once. Officers open the desk. Admins open the console."
      checking={staff.checking}
      error={staff.error ?? (notice ? STAFF_NOTICES[notice] : null)}
    />
  );
}
