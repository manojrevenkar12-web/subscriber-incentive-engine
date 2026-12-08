import { motion } from "framer-motion";
import type { Report } from "../../data/types";
import { ACTIONS, pct } from "../../ui/format";

const SHOW = ["rules", "churn_targeting", "engine", "engine_myopic"];

export function Mix({ report }: { report: Report }) {
  const d = report.summary.designs;
  const used = ACTIONS.filter((a) => SHOW.some((k) => (d[k]?.mix[a.id] ?? 0) > 0.002));
  return (
    <div className="panel" style={{ display: "grid", gap: 14 }}>
      <div className="keys" aria-label="Offer types">
        {used.map((a) => (
          <span className="key" key={a.id}>
            <span className="swatch" style={{ background: a.color }} />
            {a.label}
          </span>
        ))}
        <span className="key">
          <span className="swatch" style={{ border: "1.5px dashed var(--rule)" }} />
          No offer
        </span>
      </div>
      {SHOW.filter((k) => d[k]).map((k) => (
        <div className="mix-row" key={k}>
          <span className="small">{report.labels[k]}</span>
          <div className="mix-track" role="img" aria-label={`${report.labels[k]}: ${used.map((a) => `${a.label} ${pct(d[k].mix[a.id] ?? 0)}`).join(", ")}`}>
            {used.map((a) => {
              const share = d[k].mix[a.id] ?? 0;
              return share > 0.002 ? (
                <motion.div
                  key={a.id}
                  className="mix-seg"
                  title={`${a.label}: ${pct(share)}`}
                  style={{ background: a.color }}
                  initial={{ width: 0 }}
                  animate={{ width: `${100 * share}%` }}
                  transition={{ duration: 0.4, ease: [0.2, 0, 0, 1] }}
                />
              ) : null;
            })}
            <div className="mix-none" />
          </div>
        </div>
      ))}
    </div>
  );
}
