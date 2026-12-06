import { useEffect, useState } from "react";
import {
  House,
  CheckSquare,
  Package,
  BarChart3,
  Wallet,
  Settings,
  Users,
  Truck,
  Lightbulb,
  Zap,
  Table2,
  FileChartColumn,
  Sparkles,
  Layers,
  MessageSquare,
  CircleHelp,
  Circle,
  Search,
  TrendingUp,
} from "lucide-react";
import { shell } from "../i18n/shell";
export type NavId = keyof typeof shell.sections | "help" | "seo";
const fallback = {
  home: House,
  tasks: CheckSquare,
  products: Package,
  sales: BarChart3,
  finance: Wallet,
  settings: Settings,
  team: Users,
  supply: Truck,
  insights: TrendingUp,
  seo: Search,
  "new-products": Lightbulb,
  autopilot: Zap,
  tables: Table2,
  reports: FileChartColumn,
  factory: Sparkles,
  editor: Layers,
  feedback: MessageSquare,
  help: CircleHelp,
};
type Entry = { src: string; src2x?: string };
function localAsset(value: unknown): value is string {
  return (
    typeof value === "string" && /^\/nav-icons\/[\w@.-]+\.webp$/.test(value)
  );
}
let manifestRequest: Promise<Record<string, Entry>> | undefined;
function readManifest() {
  return (manifestRequest ??= fetch("/nav-icons/manifest.json")
    .then(async (response) => {
      if (
        !response.ok ||
        !response.headers.get("content-type")?.includes("json")
      )
        return {};
      const data: unknown = await response.json();
      return data && typeof data === "object" && !Array.isArray(data)
        ? (data as Record<string, Entry>)
        : {};
    })
    .catch(() => ({})));
}
export function NavIcon({
  id,
  size = 20,
  appearance = "outline",
}: {
  id: string;
  size?: 20 | 24 | 28;
  appearance?: "outline" | "illustrated";
}) {
  const [manifest, setManifest] = useState<Record<string, Entry>>({});
  useEffect(() => {
    if (appearance !== "illustrated") return;
    let active = true;
    void readManifest().then((data) => {
      if (active) setManifest(data);
    });
    return () => {
      active = false;
    };
  }, [appearance]);
  const entry = appearance === "illustrated" ? manifest[id] : undefined;
  const [failed, setFailed] = useState("");
  const [loaded, setLoaded] = useState("");
  const src = entry && localAsset(entry.src) ? entry.src : "";
  const Icon = fallback[id as NavId] ?? Circle;
  return (
    <span
      className="nav-icon"
      data-appearance={appearance}
      style={{ width: size, height: size }}
      aria-hidden="true"
    >
      {(!src || failed === src || loaded !== src) && (
        <Icon size={size} strokeWidth={1.75} />
      )}
      {src && failed !== src && (
        <img
          src={src}
          srcSet={
            entry?.src2x && localAsset(entry.src2x)
              ? `${src} 1x, ${entry.src2x} 2x`
              : undefined
          }
          alt=""
          width={size}
          height={size}
          decoding="async"
          data-loaded={loaded === src}
          onLoad={() => setLoaded(src)}
          onError={() => setFailed(src)}
        />
      )}
    </span>
  );
}
