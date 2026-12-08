import { motion } from "framer-motion";
import { useState } from "react";
import type { Report } from "../../data/types";
import { Segmented } from "../../ui/Segmented";
import { eur } from "../../ui/format";

const ORDER = ["engine", "engine_no_guard", "engine_no_abuse", "engine_no_payment", "engine_myopic", "churn_targeting", "rules_compliant", "rules"];

type Row = { id: string; mean: number; lo: number; hi: number };

export function rowsFor(report: Report, seed: number | "all"): Row[] {
  if (seed === "all") {
    const d = report.summary.designs;
    return ORDER.filter((k) => d[k]).map((k) => ({ id: k, mean: d[k].incremental_per_1000, lo: d[k].incremental_per_1000_lo, hi: d[k].incremental_per_1000_hi }));
  }
  const w = report.worlds.find((x) => x.seed === seed);
  if (!w) return [];
  return ORDER.filter((k) => w.designs[k]).map((k) => ({ id: k, ...w.designs[k].incremental_per_1000 }));
}

export function Designs({ report }: { report: Report }) {
  const [seed, setSeed] = useState<number | "all">("all");
  const rows = rowsFor(report, seed);
  const lo = Math.min(0, ...rows.map((r) => r.lo));
  const hi = Math.max(0, ...rows.map((r) => r.hi));
  const x = (v: number) => (100 * (v - lo)) / (hi - lo || 1);
  return (
    <div className="panel">
      <div className="section-head" style={{ marginBottom: 16 }}>
        <p className="legend-note">26-week margin added per 1,000 customers against sending no offers. Line: 90% interval.</p>
        <Segmented
          label="Quarter"
          value={seed}
          onChange={setSeed}
          options={[{ value: "all" as const, label: "All" }, ...report.seeds.map((s) => ({ value: s, label: `Seed ${s}` }))]}
        />
      </div>
      <div className="bars" role="list">
        {rows.map((r) => {
          const left = Math.min(x(0), x(r.mean));
          const width = Math.abs(x(r.mean) - x(0));
          return (
            <div className="bar-row" role="listitem" key={r.id} aria-label={`${report.labels[r.id]}: ${eur(r.mean)}`}>
              <span className={`name${r.id === "engine" ? " lead" : ""}`}>{report.labels[r.id]}</span>
              <div className="bar-track">
                <motion.div
                  className={`bar ${r.mean >= 0 ? "gain" : "loss"}`}
                  initial={false}
                  animate={{ left: `${left}%`, width: `${width}%` }}
                  transition={{ duration: 0.28, ease: [0.2, 0, 0, 1] }}
                />
                <motion.div className="whisker" initial={false} animate={{ left: `${x(r.lo)}%`, width: `${x(r.hi) - x(r.lo)}%` }} transition={{ duration: 0.28 }} />
                <div className="bar-zero" style={{ left: `${x(0)}%` }} />
              </div>
              <span className="val num">{eur(r.mean)}</span>
            </div>
          );
        })}
      </div>
    </div>
  );
}
