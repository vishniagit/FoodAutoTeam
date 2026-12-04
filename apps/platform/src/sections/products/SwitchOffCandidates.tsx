import { ParameterLink } from "../settings/ParameterLink";
import { useState } from "react";
import type { Me } from "../../shell/model";
import { Button, Checkbox } from "../../ui/primitives";
import { ChevronRight } from "lucide-react";
import { QueryState } from "../../shell/Screens";
import { date } from "../../lib/format";
import { useCandidates } from "./status-api";
import { canChangeStatus, type Target } from "./status-model";
import {
  ExtendPauseDialog,
  RestoreDialog,
  SwitchOffDialog,
} from "./ProductStatus";
import { s } from "./status-copy";
import "./status.css";

export function SwitchOffCandidates({ me }: { me: Me }) {
  const query = useCandidates(me);
  const [selected, setSelected] = useState<string[]>([]);
  const [off, setOff] = useState<Target[] | null>(null);
  const [restore, setRestore] = useState<Target[] | null>(null);
  const [extend, setExtend] = useState(false);
  const write = canChangeStatus(me.permissions);
  const idle = query.data?.idle ?? [],
    due = query.data?.resume_due ?? [];
  const picked = idle.filter((row) => selected.includes(row.id));
  const close = () => {
    setOff(null);
    setSelected([]);
  };
  return (
    <section className="sku-candidates" id="switch-off-candidates" aria-label={s.candidates}>
      <QueryState
        pending={query.isPending}
        error={query.error}
        retry={() => void query.refetch()}
      />
      <details>
        <summary>
          <ChevronRight size={16} aria-hidden="true" />
          <span>
            {s.candidates}: {query.data ? idle.length : s.noData}
          </span>
        </summary>
        <div className="sku-candidate-content">
          {query.data && <p className="muted">
            {s.candidatesHint(query.data.days)} <ParameterLink parameter="catalog.idle_days" label={s.candidates} />
          </p>}
          {query.data && !idle.length && <p>{s.idleEmpty}</p>}
          {idle.map((row) => (
            <div className="sku-candidate-row" key={row.id}>
              {write && (
                <Checkbox
                  label={s.select(row.name)}
                  checked={selected.includes(row.id)}
                  onChange={(checked) =>
                    setSelected((old) =>
                      checked
                        ? [...old, row.id]
                        : old.filter((id) => id !== row.id),
                    )
                  }
                />
              )}
              <div>
                <a href={`/products/${encodeURIComponent(row.id)}`}>
                  {row.name}
                </a>
                <small>
                  {row.code} · {s.lastSale}:{" "}
                  {row.last_sale ? date(row.last_sale) : s.noSales} · {s.stock}:{" "}
                  {row.stock}
                </small>
              </div>
            </div>
          ))}
          {write && idle.length > 0 && (
            <Button
              disabled={!picked.length}
              onClick={() => {
                setExtend(false);
                setOff(picked);
              }}
            >
              {s.selected}
            </Button>
          )}
        </div>
      </details>
      <details>
        <summary>
          <ChevronRight size={16} aria-hidden="true" />
          <span>
            {s.due}: {query.data ? due.length : s.noData}
          </span>
        </summary>
        <div className="sku-candidate-content">
          {query.data && !due.length && <p>{s.dueEmpty}</p>}
          {due.map((row) => (
            <div className="sku-candidate-row" key={row.id}>
              <div>
                <a href={`/products/${encodeURIComponent(row.id)}`}>
                  {row.name}
                </a>
                <small>
                  {row.code} · {date(row.resume_on)} · {row.reason_label}
                </small>
              </div>
              {write && (
                <div className="sku-candidate-actions">
                  <Button onClick={() => setRestore([row])}>{s.restore}</Button>
                  <Button
                    onClick={() => {
                      setExtend(true);
                      setOff([row]);
                    }}
                  >
                    {s.extend}
                  </Button>
                </div>
              )}
            </div>
          ))}
        </div>
      </details>
      {off &&
        (extend ? (
          <ExtendPauseDialog target={off[0]} me={me} close={close} />
        ) : (
          <SwitchOffDialog
            targets={off}
            me={me}
            close={close}
            initial={{ status: "paused", reason: "low_sales" }}
          />
        ))}
      {restore && (
        <RestoreDialog
          targets={restore}
          me={me}
          close={() => setRestore(null)}
        />
      )}
    </section>
  );
}
