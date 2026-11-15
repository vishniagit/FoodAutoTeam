import { msg } from "./i18n/ru";
import { StrictMode, lazy, Suspense } from "react";
import { createRoot } from "react-dom/client";
import {
  createRootRoute,
  createRoute,
  createRouter,
  RouterProvider,
  Navigate,
  useParams,
} from "@tanstack/react-router";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { registerSW } from "virtual:pwa-register";
import { toast } from "sonner";
import App from "./App";
import { loadSnapshot } from "./lab/model";
const Gallery = lazy(() => import("./lab/Gallery"));
const Screens = lazy(() => import("./lab/Screens"));
import { screens } from "./lab/content";
import { EmptyState, Skeleton, Button } from "./ui/primitives";
import "./ui/tokens.css";
import "./ui/directions.tokens.css";
import "./ui/personalization.tokens.css";
import "./styles.css";

const root = createRootRoute({
  component: App,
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
  component: () => (
    <Navigate to="/lab/screens/$screenId" params={{ screenId: "day" }} />
  ),
});
const lab = createRoute({
  getParentRoute: () => root,
  path: "/lab",
  component: () => (
    <Suspense fallback={<Skeleton rows={8} />}>
      <Gallery />
    </Suspense>
  ),
});
const screen = createRoute({
  getParentRoute: () => root,
  path: "/lab/screens/$screenId",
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
const router = createRouter({
  routeTree: root.addChildren([index, lab, screen]),
  defaultPreload: "intent",
  defaultViewTransition: !matchMedia("(prefers-reduced-motion: reduce)")
    .matches,
});
declare module "@tanstack/react-router" {
  interface Register {
    router: typeof router;
  }
}
const client = new QueryClient({
  defaultOptions: {
    queries: { staleTime: 60_000, retry: false, refetchOnWindowFocus: false },
  },
});
if (import.meta.env.PROD) {
  const update = registerSW({
    onNeedRefresh: () =>
      toast(msg("dostupna_novaya_versiya"), {
        action: { label: msg("obnovit"), onClick: () => void update(true) },
      }),
  });
}
await loadSnapshot();
createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={client}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  </StrictMode>,
);
