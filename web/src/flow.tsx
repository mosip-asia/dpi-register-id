import { createContext, useContext, useEffect, useMemo, useState } from "react";
import { ACTIVITY_TOKEN_KEY, ACTIVITY_UIN_KEY, activityUin, clearActivityToken, SESSION_CLEARED_EVENT } from "./api";
import { citizenFields } from "./identityFields";

export type FaceScan = {
  descriptors: number[][];
  blinkCount: number;
  sweepYaws: number[];
  challengeId: string;
};

export type FlowState = {
  fullName: string;
  gender: string;
  dateOfBirth: string;
  email: string;
  phone: string;
  referenceIdentityNumber: string;
  addressLine1: string;
  addressLine2: string;
  addressLine3: string;
  city: string;
  zone: string;
  province: string;
  region: string;
  postalCode: string;
  emailSent: boolean | null;
  consentAccepted: boolean;
  researchOptIn: boolean;
  photoDataUrl: string | null;
  scan: FaceScan | null;
  uin: string | null;
  /** Number typed on the prove screen. It never replaces the issued UIN. */
  proveUin: string | null;
  enrolled: boolean;
  /** Stays on after an ID is issued. Clearing the prove UIN does not turn it off. */
  detailsLocked: boolean;
  recordStatus: string | null;
  serviceName: string;
  attemptsLeft: number;
  lastMessage: string | null;
  lastDistance: number | null;
  verified: boolean;
  applicationCode: string | null;
  applicationExpiresAt: number | null;
  applicationReason: "no-camera" | "camera-quality" | null;
};

const empty: FlowState = {
  fullName: "",
  gender: "",
  dateOfBirth: "",
  email: "",
  phone: "",
  referenceIdentityNumber: "",
  addressLine1: "",
  addressLine2: "",
  addressLine3: "",
  city: "",
  zone: "",
  province: "",
  region: "",
  postalCode: "",
  emailSent: null,
  consentAccepted: false,
  researchOptIn: false,
  photoDataUrl: null,
  scan: null,
  uin: null,
  proveUin: null,
  enrolled: false,
  detailsLocked: false,
  recordStatus: null,
  serviceName: "Sandbox service",
  attemptsLeft: 3,
  lastMessage: null,
  lastDistance: null,
  verified: false,
  applicationCode: null,
  applicationExpiresAt: null,
  applicationReason: null,
};

type FlowApi = FlowState & {
  update: (patch: Partial<FlowState>) => void;
  setProveUin: (value: string) => void;
  reset: () => void;
};

/** Digits only, so a hyphen or a space does not make one registration number look like another. */
export function registrationDigits(value: string | null | undefined) {
  return (value ?? "").replace(/[\s-]/g, "");
}

export function sameRegistration(a: string | null | undefined, b: string | null | undefined) {
  const left = registrationDigits(a);
  const right = registrationDigits(b);
  return left !== "" && left === right;
}

/** Prove number currently stored for this tab. Safe to read after the prove screen has unmounted. */
export function storedProveDigits() {
  try {
    const raw = sessionStorage.getItem("register-id-flow");
    if (!raw) return "";
    const parsed = JSON.parse(raw) as { proveUin?: unknown };
    return registrationDigits(typeof parsed.proveUin === "string" ? parsed.proveUin : "");
  } catch {
    return "";
  }
}

const lockedDetailFields = new Set<string>(citizenFields);

/** True after submit has returned a UIN and the ID card is on screen. */
export function identityIssued(state: { detailsLocked: boolean; enrolled: boolean; uin: string | null }) {
  return state.detailsLocked || (state.enrolled && Boolean((state.uin ?? "").trim()));
}

function hydrate(parsed: Partial<FlowState>): FlowState {
  const next = { ...empty, ...parsed, verified: false };
  if (!(next.proveUin ?? "").trim() && !next.enrolled && (next.uin ?? "").trim()) {
    next.proveUin = next.uin;
    next.uin = null;
  }
  if (next.enrolled && (next.uin ?? "").trim()) next.detailsLocked = true;
  return next;
}

function allowedPatch(current: FlowState, patch: Partial<FlowState>) {
  const issued = identityIssued(current);
  return Object.fromEntries(
    Object.entries(patch).filter(([key, value]) => {
      if (key === "detailsLocked") return false;
      if (issued && lockedDetailFields.has(key)) return false;
      if (issued && key === "uin" && !sameRegistration(typeof value === "string" ? value : "", current.uin)) {
        return false;
      }
      return true;
    }),
  ) as Partial<FlowState>;
}

const FlowContext = createContext<FlowApi | null>(null);

/** True when this tab still holds a citizen visit the next person should not see. */
export function flowHoldsCitizenData(state: FlowState) {
  return Boolean(
    (state.uin ?? "").trim() ||
      (state.proveUin ?? "").trim() ||
      state.fullName.trim() ||
      state.gender.trim() ||
      state.dateOfBirth.trim() ||
      state.email.trim() ||
      state.phone.trim() ||
      state.referenceIdentityNumber.trim() ||
      state.addressLine1.trim() ||
      state.addressLine2.trim() ||
      state.addressLine3.trim() ||
      state.city.trim() ||
      state.zone.trim() ||
      state.province.trim() ||
      state.region.trim() ||
      state.postalCode.trim() ||
      state.photoDataUrl ||
      state.scan ||
      state.applicationCode ||
      state.enrolled ||
      state.detailsLocked ||
      state.consentAccepted ||
      state.recordStatus ||
      (state.lastMessage ?? "").trim(),
  );
}

export function FlowProvider({ children }: { children: React.ReactNode }) {
  const [state, setState] = useState<FlowState>(() => {
    const saved = sessionStorage.getItem("register-id-flow");
    if (!saved) return empty;
    try {
      const parsed = JSON.parse(saved) as Partial<FlowState>;
      const next = hydrate(parsed);
      const bareProveNumber = !(parsed.proveUin ?? "").trim() && !parsed.enrolled && Boolean((parsed.uin ?? "").trim());
      if (bareProveNumber) {
        sessionStorage.setItem("register-id-flow", JSON.stringify({ ...next, verified: false }));
      }
      return next;
    } catch {
      return empty;
    }
  });

  useEffect(() => {
    try {
      const token = sessionStorage.getItem(ACTIVITY_TOKEN_KEY);
      const subject = sessionStorage.getItem(ACTIVITY_UIN_KEY);
      if ((token && !subject?.trim()) || (subject && !token?.trim())) clearActivityToken();
    } catch {
      // Private-mode storage can throw. A token without its UIN is still ignored on read.
    }
  }, []);

  useEffect(() => {
    function onPageShow(event: PageTransitionEvent) {
      if (!event.persisted) return;
      let flowGone = true;
      let activityGone = true;
      try {
        flowGone = sessionStorage.getItem("register-id-flow") == null;
        const token = sessionStorage.getItem(ACTIVITY_TOKEN_KEY);
        const subject = sessionStorage.getItem(ACTIVITY_UIN_KEY);
        if ((token && !subject?.trim()) || (subject && !token?.trim())) clearActivityToken();
        activityGone = !token?.trim() || !subject?.trim();
      } catch {
        flowGone = true;
        activityGone = true;
      }
      if (flowGone && activityGone) setState(empty);
    }
    window.addEventListener("pageshow", onPageShow);
    return () => window.removeEventListener("pageshow", onPageShow);
  }, []);

  const api = useMemo<FlowApi>(() => {
    function update(patch: Partial<FlowState>) {
      setState((current) => {
        let nextPatch = allowedPatch(current, patch);
        if ("proveUin" in patch) {
          const incoming = typeof patch.proveUin === "string" ? patch.proveUin : "";
          if (registrationDigits(incoming) !== registrationDigits(current.proveUin)) {
            if (!sameRegistration(incoming, activityUin())) clearActivityToken();
            nextPatch = {
              ...nextPatch,
              proveUin: incoming,
              verified: false,
              lastMessage: null,
              lastDistance: null,
              attemptsLeft: 3,
            };
          }
        }
        const next = { ...current, ...nextPatch };
        if (current.detailsLocked || (next.enrolled && (next.uin ?? "").trim())) next.detailsLocked = true;
        sessionStorage.setItem("register-id-flow", JSON.stringify({ ...next, verified: false }));
        return next;
      });
    }
    return {
      ...state,
      update,
      setProveUin(value: string) {
        update({ proveUin: value });
      },
      reset() {
        try {
          sessionStorage.removeItem("register-id-flow");
        } catch {
          // Private-mode storage can throw. The in-memory reset still runs.
        }
        clearActivityToken();
        setState(empty);
        window.dispatchEvent(new Event(SESSION_CLEARED_EVENT));
      },
    };
  }, [state]);

  return <FlowContext.Provider value={api}>{children}</FlowContext.Provider>;
}

export function useFlow() {
  const value = useContext(FlowContext);
  if (!value) throw new Error("useFlow must be used inside FlowProvider");
  return value;
}
