// These modules bring styles into the lazy shell chunk in cascade order.
import "../help/FieldHelp";
import AIAnswerHost from "../sections/ai/AIAnswer";
import "../help/Help";
import { useFocusVisibility } from "../ui/useFocusVisibility";
import { useCallback, useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter, useRouterState } from "@tanstack/react-router";
import { MotionConfig } from "motion/react";
import { Toaster, toast } from "sonner";
import { api } from "../api/client";
import { shell as s } from "../i18n/shell";
import { Button } from "../ui/primitives";
import "./JobQueue";
import { Auth } from "./Auth";
import { QueryState } from "./Screens";
import { ApiError, getMe, result, sessionKey, safeReturn, type Me } from "./model";
import "./Notifications";
import "./shell.css";
import "./mobile.css";
import { InteractionHost } from "../ui/InteractionHost";
import "./v6.css";
import "./refinement.css";
import "./workspace.tokens.css";
import "./workspace.css";
import { Workspace } from "./WorkspaceShell";

export default function LiveApp() {
  useFocusVisibility();
  const client = useQueryClient();
  const router = useRouter();
  const pathname = useRouterState({
    select: (state) => state.location.pathname,
  });
  const [expired, setExpired] = useState(false);
  const [online, setOnline] = useState(navigator.onLine);
  const [hasInvite, setHasInvite] = useState(() =>
    new URLSearchParams(location.hash.slice(1)).has("setup"),
  );
  const me = useQuery<Me | null>({
    queryKey: sessionKey,
    queryFn: getMe,
    retry: false,
    staleTime: 60_000,
  });
  const go = useCallback((path: string) => {
    if (!path.startsWith("?")) return router.history.push(path);
    const params = new URLSearchParams(location.search);
    new URLSearchParams(path.slice(1)).forEach((value, key) => params.set(key, value));
    router.history.push(`${location.pathname}?${params}`);
  }, [router]);
  useEffect(() => {
    const sync = () => setOnline(navigator.onLine);
    window.addEventListener("online", sync);
    window.addEventListener("offline", sync);
    return () => {
      window.removeEventListener("online", sync);
      window.removeEventListener("offline", sync);
    };
  }, []);
  useEffect(() => {
    const check = (event: Event) => {
      const code = (event as CustomEvent<number>).detail;
      if (code === 403) {
        void client.invalidateQueries({ queryKey: sessionKey });
        return;
      }
      if (!client.getQueryData<Me>(sessionKey)) return;
      setExpired(true);
      void client.cancelQueries({ queryKey: ["platform"] });
      client.removeQueries({ queryKey: ["platform"] });
      client.setQueryData(sessionKey, null);
      if (!location.pathname.startsWith("/auth/"))
        router.history.replace(
          `/login?returnTo=${encodeURIComponent(safeReturn(location.pathname + location.search))}`,
        );
    };
    window.addEventListener("platform:auth-check", check);
    return () => window.removeEventListener("platform:auth-check", check);
  }, [client, router]);
  useEffect(() => {
    if (
      me.isError &&
      me.error instanceof ApiError &&
      me.error.status === 401 &&
      !pathname.startsWith("/auth/") &&
      pathname !== "/login"
    )
      router.history.replace(
        `/login?returnTo=${encodeURIComponent(safeReturn(pathname + location.search))}`,
      );
    if (me.data && !hasInvite && (pathname === "/login" || pathname === "/"))
      router.history.replace(
        safeReturn(new URLSearchParams(location.search).get("returnTo")),
      );
  }, [me.isError, me.error, me.data, pathname, router, hasInvite]);
  const auth =
    hasInvite || pathname === "/auth/setup" || pathname === "/accept-invite"
      ? "setup"
      : pathname === "/password" && me.data
        ? "password"
        : "login";
  const onDone = () => {
    setExpired(false);
    setHasInvite(false);
    go(safeReturn(new URLSearchParams(location.search).get("returnTo")));
  };
  return (
    <MotionConfig reducedMotion="user">
      {(!online || (me.isError && !(me.error instanceof ApiError))) &&
      !me.data ? (
        <main className="auth-page" id="content">
          <section className="auth-card">
            <h1>{s.offline}</h1>
            <p>{s.offlineHint}</p>
            <Button onClick={() => void me.refetch()}>{s.retry}</Button>
          </section>
        </main>
      ) : auth === "setup" ||
        auth === "password" ||
        (!me.data &&
          (pathname === "/login" ||
            (me.error instanceof ApiError && me.error.status === 401))) ? (
        <Auth mode={auth} onDone={onDone} expired={expired} />
      ) : me.data ? (
        <Workspace
          me={me.data}
          pathname={pathname}
          go={go}
          onLogout={async () => {
            try {
              await result(api.POST("/auth/logout"));
              await client.cancelQueries();
              client.clear();
              client.setQueryData(sessionKey, null);
              setExpired(false);
              go("/login");
            } catch {
              toast.error(s.networkError);
            }
          }}
        />
      ) : (
        <main className="auth-page" id="content">
          <section className="auth-card">
            <h1>{s.brand}</h1>
            <QueryState
              pending={me.isPending}
              error={me.error}
              retry={() => void me.refetch()}
            />
          </section>
        </main>
      )}
      <Toaster richColors closeButton position="bottom-right" />
      {me.data && <InteractionHost me={me.data} go={go} />}
      {me.data && <AIAnswerHost />}
    </MotionConfig>
  );
}
