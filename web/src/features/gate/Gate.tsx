import type { Report } from "../../data/types";
import { cents } from "../../ui/format";

const ORDER = ["engine", "engine_no_abuse", "engine_myopic", "churn_targeting", "rules", "engine_no_guard"];

export function Gate({ report }: { report: Report }) {
  const g = report.summary.gate;
  const n = report.seeds.length;
  return (
    <div className="panel">
      <table>
        <thead>
          <tr>
            <th>Candidate</th>
            <th className="r">True gain per customer</th>
            <th className="r">Doubly robust estimate</th>
            <th className="r">Shipped</th>
            <th className="r">Should have</th>
          </tr>
        </thead>
        <tbody>
          {ORDER.filter((c) => g.per_candidate[c]).map((c) => {
            const p = g.per_candidate[c];
            const wrong = p.shipped > p.should;
            return (
              <tr key={c}>
                <td>{report.labels[c]}</td>
                <td className="r num">{cents(p.truth_vs_incumbent)}</td>
                <td className="r num">{cents(p.dr_vs_incumbent)}</td>
                <td className={`r num ${wrong ? "miss" : ""}`}>
                  {p.shipped}/{n}
                </td>
                <td className="r num">
                  {p.should}/{n}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <p className="small muted" style={{ marginTop: 12 }}>
        Against {report.labels[g.incumbent].toLowerCase()}. {g.correct} of {g.calls} calls right, {g.wrong_ships} worse candidates shipped, {g.missed_ships} better ones held back.
      </p>
    </div>
  );
}
