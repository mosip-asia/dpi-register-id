import { Link, useNavigate, useRouterState } from "@tanstack/react-router";
import { motion, useReducedMotion } from "motion/react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { activityToken, loginLogout } from "./api";
import { StaffLiveBanner } from "./staffLive";
import { flowHoldsCitizenData, identityIssued, useFlow } from "./flow";

const enrollSteps = [
  { name: "Start", to: "/" },
  { name: "Consent", to: "/enroll/consent" },
  { name: "Your details", to: "/enroll/details" },
  { name: "Your address", to: "/enroll/address" },
  { name: "Face check", to: "/enroll/tutorial" },
  { name: "Camera", to: "/enroll/camera" },
  { name: "Photo", to: "/enroll/capture" },
  { name: "Review", to: "/enroll/review" },
  { name: "ID", to: "/enroll/ready" },
] as const;

export const enrollStepCount = enrollSteps.length;

const proveSteps = [
  { name: "Service", to: "/prove" },
  { name: "Your ID", to: "/prove/id" },
  { name: "Face check", to: "/prove/check" },
  { name: "Result", to: "/prove/verified" },
] as const;

export function Frame({
  stepIndex,
  stepCount,
  kicker,
  title,
  lede,
  aside,
  wide = false,
  children,
}: {
  stepIndex?: number;
  stepCount?: number;
  kicker?: string;
  title: string;
  lede?: string;
  aside?: ReactNode;
  wide?: boolean;
  children?: ReactNode;
}) {
  const reduce = useReducedMotion();
  const flow = useFlow();
  const steps = stepCount === 4 ? proveSteps : stepCount === enrollStepCount ? enrollSteps : [];
  const pastEnd = Boolean(stepIndex && steps.length > 0 && stepIndex > steps.length);
  const phoneStep =
    stepIndex && stepCount && stepIndex <= stepCount
      ? `Step ${stepIndex} of ${stepCount}${kicker ? `, ${kicker}` : ""}`
      : kicker;

  const frameClass = ["frame", steps.length === 0 ? "is-plain" : "", wide ? "is-wide" : ""]
    .filter(Boolean)
    .join(" ");

  return (
    <div className={frameClass}>
      {steps.length > 0 ? (
        <nav className="rail" aria-label="Progress">
          <ol>
            {steps.map((step, index) => {
              const number = index + 1;
              const done = pastEnd || (stepIndex !== undefined && number < stepIndex);
              const current = !pastEnd && number === stepIndex;
              const className = current ? "is-current" : done ? "is-done" : undefined;
              const reviewStillOpen = Boolean(flow.photoDataUrl && flow.scan);
              const detailsLocked =
                identityIssued(flow) &&
                (step.to === "/enroll/details" || step.to === "/enroll/address" || step.to === "/enroll/review");
              const canOpen = !detailsLocked && (step.to !== "/enroll/review" || reviewStillOpen);
              return (
                <li key={step.to}>
                  {done && canOpen ? (
                    <Link to={step.to} className={className}>
                      {step.name}
                    </Link>
                  ) : (
                    <span className={className} aria-current={current ? "step" : undefined}>
                      {step.name}
                    </span>
                  )}
                </li>
              );
            })}
          </ol>
        </nav>
      ) : null}
      <motion.div
        className="frame-body"
        initial={reduce ? false : { opacity: 0 }}
        animate={{ opacity: 1 }}
        transition={{ duration: 0.16, ease: [0.2, 0, 0, 1] }}
      >
        {phoneStep ? <p className="kicker">{phoneStep}</p> : null}
        <h1>{title}</h1>
        {lede ? <p className="lede">{lede}</p> : null}
        {children}
      </motion.div>
      {aside ? <aside className="aside">{aside}</aside> : null}
    </div>
  );
}

export function UpdateDetailsControl() {
  const issued = identityIssued(useFlow());
  if (!issued) {
    return (
      <Link to="/enroll/details" className="secondary">
        Update details
      </Link>
    );
  }
  return (
    <>
      <button type="button" className="secondary" disabled>
        Update details
      </button>
      <p className="details-lock">These details are locked after your ID is issued.</p>
    </>
  );
}

export function CopyValue({ value }: { value: string }) {
  const [state, setState] = useState<"idle" | "loading" | "success" | "error">("idle");

  useEffect(() => {
    if (state !== "success" && state !== "error") return;
    const timer = window.setTimeout(() => setState("idle"), 2000);
    return () => window.clearTimeout(timer);
  }, [state]);

  async function onCopy() {
    setState("loading");
    try {
      await navigator.clipboard.writeText(value);
      setState("success");
    } catch {
      setState("error");
    }
  }

  const label =
    state === "loading" ? "Copying" : state === "success" ? "Copied" : state === "error" ? "Copy failed" : "Copy";

  return (
    <button
      type="button"
      className="quiet"
      data-state={state === "idle" ? undefined : state}
      disabled={state === "loading"}
      onClick={() => void onCopy()}
    >
      {label}
    </button>
  );
}

export function ClearBrowser({
  tone = "panel",
  priority = "primary",
}: {
  tone?: "panel" | "bar";
  priority?: "primary" | "secondary";
}) {
  const navigate = useNavigate();
  const { reset } = useFlow();
  const [confirming, setConfirming] = useState(false);
  const confirmRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (confirming) confirmRef.current?.focus();
  }, [confirming]);

  async function clear() {
    // Also end the login, or the next person could open My ID with no face check.
    try {
      await loginLogout();
    } catch {
      // Clear the browser even when the server cannot be reached.
    }
    reset();
    navigate({ to: "/", replace: true });
  }

  const idleClass = tone === "bar" || priority === "secondary" ? "secondary" : "primary";
  const actions = (
    <div className="actions" role="group" aria-label="Clear this browser">
      {confirming ? (
        <>
          <button ref={confirmRef} type="button" className="primary clear-browser-action" onClick={() => void clear()}>
            Yes, clear this browser
          </button>
          <button type="button" className="quiet" onClick={() => setConfirming(false)}>
            Not yet
          </button>
        </>
      ) : (
        <button type="button" className={`${idleClass} clear-browser-action`} onClick={() => setConfirming(true)}>
          Clear this browser for the next person
        </button>
      )}
    </div>
  );

  if (tone === "bar") return actions;

  return (
    <section className="leave-machine" aria-label="Leave this machine">
      <p>
        The next person on this machine should not see this visit. Clearing removes the ID, name, photo, and activity
        from this browser. The ID on the server stays. A card already saved as a file stays in Downloads.
      </p>
      {actions}
    </section>
  );
}

export function Shell({ children }: { children: ReactNode }) {
  const pathname = useRouterState({ select: (state) => state.location.pathname });
  const flow = useFlow();
  const staff =
    pathname === "/staff" || pathname.startsWith("/desk") || pathname.startsWith("/admin");
  const dedicatedLeave =
    pathname === "/id" ||
    pathname === "/prove/verified" ||
    pathname === "/prove/unmatched" ||
    (pathname === "/prove/check" && flow.attemptsLeft === 0);
  const grant = activityToken();
  const showSharedBar = !staff && !dedicatedLeave && (flowHoldsCitizenData(flow) || Boolean(grant));

  return (
    <>
      <StaffLiveBanner />
      <header className="app-header">
        <div className="lockup">
          <strong className="institute">Asian Institute of Technology</strong>
          <span className="lockup-rule" aria-hidden="true" />
          <div className="brand-block">
            <Link to="/" className="brand">
              register-id
            </Link>
            <span className="brand-note">Citizen Registration Gateway</span>
          </div>
        </div>
        <nav className="app-nav" aria-label="Portal">
          <Link to="/enroll/consent">Enroll</Link>
          {/* My ID needs a login with ID number + face. The page sends you to Log in. */}
          <Link to="/id">My ID</Link>
          {staff ? null : <a href="/api/login/start?return=/id">Log in</a>}
          <Link to="/staff" aria-current={staff ? "page" : undefined}>
            Staff
          </Link>
        </nav>
      </header>
      {showSharedBar ? (
        <div className="shared-machine" role="region" aria-label="Shared machine">
          <p>This browser still has someone's ID. Clear it before the next person uses this machine.</p>
          <ClearBrowser tone="bar" />
        </div>
      ) : null}
      <main className={staff ? "staff-main" : undefined}>{children}</main>
    </>
  );
}
