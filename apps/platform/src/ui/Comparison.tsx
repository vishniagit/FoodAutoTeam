import type { ReactNode } from "react";
import "./comparison.css";

type ComparisonSide = { label: string; content: ReactNode };

export function Comparison({ before, after }: { before: ComparisonSide; after: ComparisonSide }) {
  return (
    <div className="comparison">
      <div className="comparison-columns">
        {[before, after].map(({ label, content }) => (
          <section key={label} className="comparison-side">
            <h3>{label}</h3>
            {content}
          </section>
        ))}
      </div>
    </div>
  );
}
