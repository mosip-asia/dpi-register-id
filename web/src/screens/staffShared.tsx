import { type ReactNode, useEffect, useRef, useState } from "react";
import { ApiError, deskLoginUrl, deskLogout, deskSession } from "../api";
import { Frame } from "../ui";

export const REASON_MIN = 3;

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

export function useStaffSession(returnTo: "/desk" | "/admin") {
  const [session, setSession] = useState<StaffSession | null>(null);
  const [checking, setChecking] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const flight = useRef<string | null>(null);

  const normalizedRole = (session?.role ?? "").trim().toLowerCase();
  const canCorrect =
    normalizedRole === "officer" || normalizedRole === "admin" || normalizedRole === "custodian";
  const canManage = normalizedRole === "admin" || normalizedRole === "custodian";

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
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [returnTo]);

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

  async function signOut() {
    setError(null);
    try {
      await deskLogout();
    } catch {
      // Clearing local state is enough if the cookie is already gone.
    }
    setSession(null);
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
    returnTo,
  };
}

export function StaffSignIn({
  returnTo,
  title,
  lede,
  checking,
  error,
}: {
  returnTo: "/desk" | "/admin";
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
            <a className="primary" href={deskLoginUrl(returnTo)}>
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
    <Frame wide title={title} lede={lede} aside={aside}>
      <div className="staff-bar">
        <p className="role-chip">Role: {role}</p>
        {actor ? <p className="staff-actor">{actor}</p> : null}
      </div>
      {error ? (
        <p className="note" role="alert">
          {error}
        </p>
      ) : null}
      {children}
      <div className="actions">
        <button type="button" className="quiet" onClick={() => void onSignOut()}>
          Sign out
        </button>
      </div>
    </Frame>
  );
}
