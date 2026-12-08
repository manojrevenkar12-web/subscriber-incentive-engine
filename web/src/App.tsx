import type { DecisionRow, Report } from "./data/types";
import { useJson } from "./data/useJson";
import { Claims } from "./features/claims/Claims";
import { Customer } from "./features/customer/Customer";
import { Designs } from "./features/designs/Designs";
import { Gate } from "./features/gate/Gate";
import { Mix } from "./features/mix/Mix";
import "./features/features.css";
import { eur, pct } from "./ui/format";
import "./ui/ui.css";

const HINT = "Run `python -m sie.cli dev`, then `python -m sie.cli readme`, in src/.";

export default function App() {
  const { state, reload } = useJson<Report>("data/report.json", HINT);
  const decisions = useJson<{ rows: DecisionRow[] }>("data/decisions.json", HINT);
  if (state.status === "loading")
    return (
      <main className="page" role="status" aria-label="Loading results">
        <div className="skeleton" style={{ height: 120, width: "70%", marginBottom: 32 }} />
        <div className="skeleton" style={{ height: 300 }} />
      </main>
    );
  if (state.status === "error")
    return (
      <main className="page state" role="alert">
        <h2>The results did not load</h2>
        <p>{state.message}</p>
        <button className="retry" onClick={reload}>
          Try again
        </button>
      </main>
    );
  const r = state.data;
  if (!r.worlds.length)
    return (
      <main className="page state">
        <h2>No quarters have run yet</h2>
        <p>{HINT}</p>
      </main>
    );
  const d = r.summary.designs;
  const s = r.summary;
  return (
    <main className="page">
      <header className="hero">
        <p className="kicker">
          Weekly incentive decisions · simulated subscribers · {r.source === "heldout" ? "held-out" : "dev"} seeds {r.seeds.join(", ")}
        </p>
        <h1>
          The engine adds <span className="gain">{eur(d.engine.incremental_per_1000)}</span> per 1,000 subscribers. Today's rules lose{" "}
          <span className="loss">{eur(Math.abs(d.rules.incremental_per_1000))}</span>.
        </h1>
        <p className="lede">
          Who gets a discount, a pause or a win-back offer, and who gets nothing, decided on predicted 26-week margin, after a guard removes silent reactivation, likely promo
          abusers and failing cards.
        </p>
        <div className="facts">
          <div className="fact">
            <b className="num">{pct(d.engine.wasted_share)}</b>
            <span>of engine spend wasted, against {pct(d.rules.wasted_share)} for the rules</span>
          </div>
          <div className="fact">
            <b className="num">{d.engine.violations_per_1000_lapsed.toFixed(0)}</b>
            <span>silent reactivations, against {d.rules.violations_per_1000_lapsed.toFixed(0)} per 1,000 lapsed</span>
          </div>
          <div className="fact">
            <b className="num">{pct(s.engine_share_of_oracle)}</b>
            <span>of what perfect knowledge of every customer would earn</span>
          </div>
        </div>
      </header>

      <section className="section">
        <h2>Every design on the same customers</h2>
        <Designs report={r} />
      </section>

      <section className="section">
        <h2>What each design offers</h2>
        <Mix report={r} />
      </section>

      <section className="section">
        <h2>One customer's decision</h2>
        <p className="muted">Risk scores first, then the guard, then the predicted margin of each allowed offer.</p>
        {decisions.state.status === "ready" ? (
          <Customer rows={decisions.state.data.rows} />
        ) : decisions.state.status === "error" ? (
          <p className="muted" role="note">
            Sample decisions are not available: {decisions.state.message}
          </p>
        ) : (
          <div className="skeleton" style={{ height: 240 }} />
        )}
      </section>

      <section className="section">
        <h2>Would the release gate ship it?</h2>
        <Gate report={r} />
      </section>

      <section className="section">
        <h2>Checks that run every quarter</h2>
        <div className="checks">
          <div className="panel check">
            <b className="num">
              {s.ab.covers}/{s.ab.worlds}
            </b>
            <span className="small muted">A/B intervals that cover the true difference</span>
          </div>
          <div className="panel check">
            <b className="num">
              €{s.ope_abs_error.dr.toFixed(2)} / €{s.ope_abs_error.ips.toFixed(2)}
            </b>
            <span className="small muted">Doubly robust vs IPS error per customer</span>
          </div>
          <div className="panel check">
            <b className="num">
              {s.messages.shipped_defects_without_gate_per_1000.toFixed(0)} → {s.messages.shipped_defects_with_gate_per_1000.toFixed(1)}
            </b>
            <span className="small muted">Defective offer messages per 1,000, without and with the gate</span>
          </div>
          <div className="panel check">
            <b className="num">{s.parity_mismatches}</b>
            <span className="small muted">Batch and stream feature values that differ, of {s.parity_values.toLocaleString("en-GB")}</span>
          </div>
        </div>
      </section>

      <section className="section">
        <h2>Claims, written before the held-out run</h2>
        <Claims report={r} />
      </section>
    </main>
  );
}
