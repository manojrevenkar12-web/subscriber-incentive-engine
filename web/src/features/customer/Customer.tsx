import { AnimatePresence, motion } from "framer-motion";
import { useState } from "react";
import type { DecisionRow } from "../../data/types";
import { ACTIONS, ACTION_LABEL, cents, pct } from "../../ui/format";

const COLOR: Record<string, string> = Object.fromEntries(ACTIONS.map((a) => [a.id, a.color]));
const ABUSE = 0.5;
const PAYMENT = 0.4;

function why(r: DecisionRow, action: string): string {
  if (r.predicted[action] != null) return "";
  if (r.optout) return "Blocked: opted out of marketing";
  if (action === "winback_silent") return "Blocked: reactivates without consent";
  if (r.lapsed !== action.startsWith("winback")) return "Not offered to this segment";
  if (!r.lapsed && r.p_abuse > ABUSE && action.startsWith("disc")) return "Blocked: abuse risk";
  if (r.p_payment > PAYMENT && (action.startsWith("disc") || action === "winback_optin")) return "Blocked: payment risk, ask for a card update";
  return "Blocked";
}

export function Customer({ rows }: { rows: DecisionRow[] }) {
  const [id, setId] = useState(rows[0]?.customer_id);
  if (!rows.length) return <p className="muted">No sample decisions yet. Run `python -m sie.cli export`, then `readme`.</p>;
  const r = rows.find((x) => x.customer_id === id) ?? rows[0];
  const base = r.predicted.none ?? 0;
  const opts = ["none", ...ACTIONS.map((a) => a.id)].filter((a) => (a.startsWith("winback") ? r.lapsed : !r.lapsed) || a === "none");
  const vals = opts.map((a) => r.predicted[a]).filter((v): v is number => v != null);
  const max = Math.max(...vals, 1);
  const gain = r.action === "none" ? 0 : (r.predicted[r.action] ?? base) - base;
  return (
    <div className="panel cust">
      <div className="cust-list" role="group" aria-label="Customer">
        {rows.map((x) => (
          <button key={x.customer_id} className="cust-btn" aria-pressed={x.customer_id === r.customer_id} onClick={() => setId(x.customer_id)}>
            {x.customer_id}
            <small>
              {x.lapsed ? "Lapsed" : "Active"} · {ACTION_LABEL[x.action]}
            </small>
          </button>
        ))}
      </div>
      <AnimatePresence mode="wait">
        <motion.div key={r.customer_id} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} transition={{ duration: 0.2 }}>
          <div className="risks">
            <div className="risk">
              <b className="num">{pct(r.p_churn)}</b>
              <span className="small muted">churn risk, 8 weeks</span>
            </div>
            <div className={`risk${r.p_abuse > ABUSE ? " over" : ""}`}>
              <b className="num">{pct(r.p_abuse)}</b>
              <span className="small muted">promo abuse</span>
            </div>
            <div className={`risk${r.p_payment > PAYMENT ? " over" : ""}`}>
              <b className="num">{pct(r.p_payment)}</b>
              <span className="small muted">failed charge ahead</span>
            </div>
          </div>
          {opts.map((a) => {
            const v = r.predicted[a];
            return (
              <div className={`opt${a === r.action ? " chosen" : ""}`} key={a}>
                <span className="opt-name small">{ACTION_LABEL[a]}</span>
                {v == null ? (
                  <span className="opt-blocked" style={{ gridColumn: "span 2" }}>
                    {why(r, a)}
                  </span>
                ) : (
                  <>
                    <div className="opt-track">
                      <motion.div
                        className="opt-bar"
                        style={{ background: COLOR[a] ?? "var(--muted)" }}
                        initial={{ width: 0 }}
                        animate={{ width: `${(100 * Math.max(v, 0)) / max}%` }}
                        transition={{ duration: 0.3, ease: [0.2, 0, 0, 1] }}
                      />
                    </div>
                    <span className="small num" style={{ textAlign: "right" }}>
                      {a === "none" ? `€${v.toFixed(0)}` : cents(v - base)}
                    </span>
                  </>
                )}
              </div>
            );
          })}
          <p className="verdict">
            {r.action === "none" ? (
              <>No offer: nothing allowed beats it by the €1 minimum.</>
            ) : (
              <>
                {ACTION_LABEL[r.action]}: {cents(gain)} expected 26-week margin over no offer.
              </>
            )}
          </p>
        </motion.div>
      </AnimatePresence>
    </div>
  );
}
