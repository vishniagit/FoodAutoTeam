import { lazyWithRetry as lazy } from "./ui/lazyWithRetry";
import { ErrorBoundary } from "./ui/ErrorBoundary";
import { queryDefaults } from "./api/resilience";
import { msg } from "./i18n/ru";
import { StrictMode, Suspense } from "react";
import { createRoot } from "react-dom/client";
import { installNumberGlue } from "./lib/number-glue";
import {
  createRootRoute,
  createRoute,
  createRouter,
  RouterProvider,
  useParams,
  Outlet,
  useRouterState,
  redirect,
} from "@tanstack/react-router";
import { canonicalSectionAddress } from "./experience/section-routing";
import { ExplainProvider } from "./explain/ExplainProvider";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { registerSW } from "virtual:pwa-register";
import { toast } from "sonner";
import { loadSnapshot } from "./lab/model";
const LabApp = lazy(() => import("./App"));
const LiveApp = lazy(() => import("./shell/LiveApp"));
const Gallery = lazy(() => import("./lab/Gallery"));
const Screens = lazy(() => import("./lab/Screens"));
import { screens } from "./lab/content";
import { EmptyState, Skeleton, Button } from "./ui/primitives";
import "./ui/tokens.css";
import "./ui/directions.tokens.css";
import "./ui/personalization.tokens.css";
import "./ui/palette-refinement.tokens.css";
import "./styles.css";
import "./ui/system.css";
import "./ui/layout.tokens.css";
import "./ui/layout.css";
import "./ui/content-phone.css";
import "./ui/apple.css";
import "./ui/blocks.css";
import { shell } from "./i18n/shell";

function RootView() {
  const pathname = useRouterState({
    select: (state) => state.location.pathname,
  });
  return (
    <Suspense fallback={<Skeleton rows={8} />}>
      {pathname.startsWith("/lab") ? (
        <LabApp />
      ) : (
        <ExplainProvider>
          <LiveApp />
          <Outlet />
        </ExplainProvider>
      )}
    </Suspense>
  );
}

const root = createRootRoute({
  beforeLoad: ({ location }) => {
    const href = canonicalSectionAddress(location.href);
    if (href) throw redirect({ href, replace: true });
  },
  component: RootView,
  errorComponent: ({ reset }) => (
    <EmptyState
      title={msg("ne_udalos_zagruzit")}
      reason={msg("page_error_reason")}
      action={<Button onClick={reset}>{msg("povtorit_v_makete")}</Button>}
    />
  ),
  notFoundComponent: () => (
    <EmptyState
      title={msg("ekran_ne_naiden")}
      reason={msg("otkroite_nuzhnyi_razdel_cherez_menyu_ili_poisk")}
    />
  ),
});
const index = createRoute({
  getParentRoute: () => root,
  path: "/",
  component: () => null,
});
const lab = createRoute({
  getParentRoute: () => root,
  path: "/lab",
  beforeLoad: loadSnapshot,
  component: () => (
    <Suspense fallback={<Skeleton rows={8} />}>
      <Gallery />
    </Suspense>
  ),
});
const screen = createRoute({
  getParentRoute: () => root,
  path: "/lab/screens/$screenId",
  beforeLoad: loadSnapshot,
  component: ScreenRoute,
});
function ScreenRoute() {
  const { screenId } = useParams({ from: "/lab/screens/$screenId" });
  const selected = screens.find((s) => s.id === screenId);
  return selected ? (
    <Suspense fallback={<Skeleton rows={8} />}>
      <Screens key={screenId} screen={selected.id} />
    </Suspense>
  ) : (
    <EmptyState
      title={msg("prototip_ne_naiden")}
      reason={msg("vyberite_odin_iz_10_ekranov_v_laboratorii")}
    />
  );
}
const liveSection = createRoute({
  getParentRoute: () => root,
  path: "/$section",
  component: () => null,
});
const liveObject = createRoute({
  getParentRoute: () => root,
  path: "/$section/$objectId",
  component: () => null,
});
const liveNested = createRoute({
  getParentRoute: () => root,
  path: "/$section/$objectId/$",
  component: () => null,
});
const setup = createRoute({
  getParentRoute: () => root,
  path: "/auth/setup",
  component: () => null,
});
const notificationOpen = createRoute({
  getParentRoute: () => root,
  path: "/notification/open",
  beforeLoad: async ({ location }) => {
    const target = new URLSearchParams(location.searchStr).get("ref");
    const { notificationPath } = await import("./shell/notification-model");
    throw redirect({ href: notificationPath(target) ?? "/home", replace: true });
  },
});
const router = createRouter({
  routeTree: root.addChildren([
    index,
    lab,
    screen,
    liveSection,
    liveObject,
    liveNested,
    setup,
    notificationOpen,
  ]),
  defaultPreload: "intent",
  // P23 restores the viewport after cached or lazy screen content settles.
  scrollRestoration: () => false,
  // A route commits before its async queries settle. Capturing the whole root
  // cross-fades stale headers and tabs over the loaded product screen.
  defaultViewTransition: false,
});
declare module "@tanstack/react-router" {
  interface Register {
    router: typeof router;
  }
}
const client = new QueryClient({
  defaultOptions: {
    queries: queryDefaults,
  },
});
if (import.meta.env.PROD) {
  const update = registerSW({
    onNeedRefresh: () =>
      toast(shell.newVersion, {
        id: "platform-update",
        duration: Infinity,
        action: { label: msg("obnovit"), onClick: () => void update(true) },
      }),
  });
}
installNumberGlue(document.body);
createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={client}>
      <ErrorBoundary><RouterProvider router={router} /></ErrorBoundary>
    </QueryClientProvider>
  </StrictMode>,
);
