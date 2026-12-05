import {
  createRootRoute,
  createRoute,
  createRouter,
  Navigate,
  Outlet,
  RouterProvider,
} from "@tanstack/react-router";
import type { ReactNode } from "react";
import { identityIssued, useFlow } from "./flow";
import { Activity } from "./screens/Activity";
import { CameraAccess } from "./screens/CameraAccess";
import { Capture } from "./screens/Capture";
import { Consent } from "./screens/Consent";
import { Admin } from "./screens/Admin";
import { Desk } from "./screens/Desk";
import { StaffGate, type StaffNotice, staffNotice } from "./screens/staffShared";
import { addressReady, detailsReady } from "./identityFields";
import { Address } from "./screens/Address";
import { Details } from "./screens/Details";
import { FaceCheck } from "./screens/FaceCheck";
import { FixDetail } from "./screens/FixDetail";
import { Help } from "./screens/Help";
import { CitizenSession } from "./screens/CitizenSession";
import { Landing } from "./screens/Landing";
import { LoginFace } from "./screens/LoginFace";
import { MyId } from "./screens/MyId";
import { Paused } from "./screens/Paused";
import { Ready } from "./screens/Ready";
import { Review } from "./screens/Review";
import { Tutorial } from "./screens/Tutorial";
import { Unmatched } from "./screens/Unmatched";
import { Verified } from "./screens/Verified";
import { YourId } from "./screens/YourId";
import { Shell } from "./ui";

const rootRoute = createRootRoute({
  component: () => (
    <Shell>
      <Outlet />
    </Shell>
  ),
});

function route<const T extends string>(path: T, component: () => ReactNode) {
  return createRoute({ getParentRoute: () => rootRoute, path, component });
}

function EnrollDetails() {
  const flow = useFlow();
  if (identityIssued(flow)) return <Navigate to="/id" />;
  if (!flow.consentAccepted) return <Navigate to="/enroll/consent" />;
  return <Details />;
}

function afterIdentity(Screen: () => ReactNode) {
  return function GatedStep() {
    const flow = useFlow();
    if (!flow.consentAccepted) return <Navigate to="/enroll/consent" />;
    if (!detailsReady(flow)) return <Navigate to="/enroll/details" />;
    if (!addressReady(flow)) return <Navigate to="/enroll/address" />;
    return <Screen />;
  };
}

function EnrollAddress() {
  const flow = useFlow();
  if (identityIssued(flow)) return <Navigate to="/id" />;
  if (!flow.consentAccepted) return <Navigate to="/enroll/consent" />;
  if (!detailsReady(flow)) return <Navigate to="/enroll/details" />;
  return <Address />;
}

function EnrollFix() {
  const flow = useFlow();
  if (identityIssued(flow)) return <Navigate to="/id" />;
  if (!flow.consentAccepted) return <Navigate to="/enroll/consent" />;
  return <FixDetail />;
}

function afterScan(Screen: () => ReactNode, { allowEnrolled = false } = {}) {
  return afterIdentity(function ScannedStep() {
    const flow = useFlow();
    const scanned = Boolean(flow.photoDataUrl && flow.scan);
    // Ready keeps showing the new ID after enrollment clears the face data.
    const issued = allowEnrolled && flow.enrolled && Boolean(flow.uin);
    if (!scanned && !issued) return <Navigate to="/enroll/capture" />;
    return <Screen />;
  });
}

function ProveCheck() {
  const { proveUin } = useFlow();
  if (!(proveUin ?? "").trim()) return <Navigate to="/prove/id" />;
  return <FaceCheck />;
}

const staffRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/staff",
  validateSearch: (search: Record<string, unknown>): { notice?: StaffNotice } => {
    const notice = staffNotice(search.notice);
    return notice ? { notice } : {};
  },
  component: StaffGate,
});

const routeTree = rootRoute.addChildren([
  route("/", Landing),
  route("/enroll/details", EnrollDetails),
  route("/enroll/address", EnrollAddress),
  route("/enroll/consent", Consent),
  route("/enroll/tutorial", afterIdentity(Tutorial)),
  route("/enroll/camera", afterIdentity(CameraAccess)),
  route("/enroll/capture", afterIdentity(Capture)),
  route("/enroll/help", Help),
  route("/enroll/paused", Paused),
  route("/enroll/review", afterScan(Review)),
  route("/enroll/fix/$field", EnrollFix),
  route("/enroll/ready", afterScan(Ready, { allowEnrolled: true })),
  // Old links to /prove go straight to the first step.
  route("/prove", () => <Navigate to="/prove/id" />),
  route("/prove/id", YourId),
  route("/prove/check", ProveCheck),
  route("/prove/verified", Verified),
  route("/prove/unmatched", Unmatched),
  route("/id", MyId),
  route("/id/activity", Activity),
  route("/login", CitizenSession),
  route("/login/face", LoginFace),
  staffRoute,
  route("/desk", Desk),
  route("/admin", Admin),
]);

const router = createRouter({ routeTree });

declare module "@tanstack/react-router" {
  interface Register {
    router: typeof router;
  }
}

export function AppRouter() {
  return <RouterProvider router={router} />;
}
