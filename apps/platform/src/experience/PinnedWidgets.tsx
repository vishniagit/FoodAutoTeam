import {
  Component,
  Suspense,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { lazyWithRetry as lazy } from "../ui/lazyWithRetry";
import { Button, Card, EmptyState, Skeleton } from "../ui/primitives";
import type { Me } from "../shell/model";
import { ScreenAddress } from "./address";
import { BlockProjection, ProjectionTitle } from "./block-context";
import {
  blockText as t,
  canReadPin,
  pinAddress,
  pinKey,
  samePin,
  type PinnedBlock,
} from "./blocks";
import { catalogBlock, layoutBlockTitle } from "./block-catalog";
import { ScreenBlock } from "./ScreenLayout";
import { useExperience } from "./context";
import "./pinned.css";
const Source = lazy(() => import("./PinnedSource"));
class WidgetBoundary extends Component<
  { children: ReactNode },
  { failed: boolean }
> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  render() {
    return this.state.failed ? (
      <EmptyState title={t.missing} reason={t.missingReason} />
    ) : (
      this.props.children
    );
  }
}
function SourceFrame({ children }: { children: ReactNode }) {
  const root = useRef<HTMLDivElement>(null);
  const [state, setState] = useState<"loading" | "ready" | "missing">(
    "loading",
  );
  useEffect(() => {
    const ready = () => {
      if (root.current?.querySelector("[data-pinned-content]"))
        setState("ready");
    };
    const observer = new MutationObserver(ready);
    if (root.current)
      observer.observe(root.current, { childList: true, subtree: true });
    ready();
    const timer = setTimeout(
      () => setState((current) => (current === "ready" ? current : "missing")),
      15_000,
    );
    return () => {
      observer.disconnect();
      clearTimeout(timer);
    };
  }, []);
  return (
    <>
      <div ref={root} className="l12-pinned-source">
        {children}
      </div>
      {state === "loading" && (
        <div aria-label={t.loading}>
          <Skeleton rows={3} />
        </div>
      )}
      {state === "missing" && (
        <EmptyState title={t.missing} reason={t.missingReason} />
      )}
    </>
  );
}
export function PinnedWidget({ me, pin }: { me: Me; pin: PinnedBlock }) {
  const experience = useExperience();
  const root = useRef<HTMLDivElement>(null);
  const [visible, setVisible] = useState(false);
  const [sourceTitle, setSourceTitle] = useState<string>();
  const allowed = canReadPin(me, pin);
  useEffect(() => {
    if (!allowed || !root.current) return;
    if (typeof IntersectionObserver === "undefined") return;
    const observer = new IntersectionObserver((entries) => {
      if (entries.some((entry) => entry.isIntersecting)) {
        setVisible(true);
        observer.disconnect();
      }
    });
    observer.observe(root.current);
    return () => observer.disconnect();
  }, [allowed]);
  const section = catalogBlock(pin.route, "card");
  const title =
    layoutBlockTitle(pin.block_id.split(".").at(-1)!) ??
    section?.title ??
    t.missing;
  return (
    <div ref={root} className="l12-pinned" data-pinned-block={pin.block_id}>
      <Card title={sourceTitle ?? title}>
        <p className="small muted">{section?.title}</p>
        <div className="row p23-inline-actions">
          <a
            href={pinAddress(pin)}
            onClick={(event) => {
              if (
                event.button ||
                event.ctrlKey ||
                event.metaKey ||
                event.shiftKey ||
                event.altKey ||
                !experience
              )
                return;
              event.preventDefault();
              experience.go(pinAddress(pin));
            }}
          >
            {t.open}
          </a>
          <Button
            variant="ghost"
            onClick={() =>
              experience?.update((current) => ({
                pinned_blocks: (current.pinned_blocks ?? []).filter(
                  (item) => !samePin(item, pin),
                ),
              }))
            }
          >
            {t.unpin}
          </Button>
        </div>
        {!allowed ? (
          <EmptyState title={t.denied} reason={t.deniedReason} />
        ) : !visible ? (
          <div aria-label={t.loading}>
            <Skeleton rows={3} />
          </div>
        ) : (
          <WidgetBoundary>
            <SourceFrame>
              <Suspense fallback={null}>
                <ProjectionTitle.Provider value={setSourceTitle}>
                  <ScreenAddress.Provider value={pinAddress(pin)}>
                    <BlockProjection.Provider value={pin}>
                      <Source me={me} pin={pin} />
                    </BlockProjection.Provider>
                  </ScreenAddress.Provider>
                </ProjectionTitle.Provider>
              </Suspense>
            </SourceFrame>
          </WidgetBoundary>
        )}
      </Card>
    </div>
  );
}
export function pinnedDayBlocks(me: Me) {
  return (me.prefs.pinned_blocks ?? []).map((pin) => (
    <ScreenBlock
      key={pinKey(pin)}
      id={pinKey(pin)}
      title={
        layoutBlockTitle(pin.block_id.split(".").at(-1)!) ??
        catalogBlock(pin.route, "card")?.title ??
        t.missing
      }
      defaultWidth="half"
      source={pin}
    >
      <PinnedWidget me={me} pin={pin} />
    </ScreenBlock>
  ));
}
