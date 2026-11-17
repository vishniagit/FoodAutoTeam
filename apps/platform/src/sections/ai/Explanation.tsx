import { rows, text } from "../../ui/Operations";
import { Button } from "../../ui/primitives";
import { ai } from "./copy";
export function strings(value: unknown): string[] {
  return Array.isArray(value)
    ? value.filter((v): v is string => typeof v === "string")
    : [];
}
export default function Explanation({
  value,
  create,
}: {
  value: Record<string, unknown>;
  create?: (text: string) => void;
}) {
  return (
    <div className="stack">
      <p>{text(value.summary)}</p>
      <ul>
        {rows(value.drivers).map((driver, i) => (
          <li key={i}>
            {text(driver.text)}
            {driver.value != null && ` · ${text(driver.value)}`}
          </li>
        ))}
      </ul>
      {!!strings(value.next_steps).length && (
        <>
          <h3>{ai.steps}</h3>
          <ul>
            {strings(value.next_steps).map((step, i) => (
              <li key={i}>
                {step}
                {create && (
                  <Button onClick={() => create(step)}>{ai.task}</Button>
                )}
              </li>
            ))}
          </ul>
        </>
      )}
      {!!strings(value.caveats).length && (
        <>
          <h3>{ai.caveats}</h3>
          <ul>
            {strings(value.caveats).map((v, i) => (
              <li key={i}>{v}</li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}
