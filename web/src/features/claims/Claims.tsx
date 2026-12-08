import type { Report } from "../../data/types";

export function Claims({ report }: { report: Report }) {
  if (!report.claims.length)
    return (
      <div className="panel">
        <p>The held-out quarters have not run yet. The claims are fixed in `configs/claims.json` and will be checked once.</p>
      </div>
    );
  const held = report.claims.filter((c) => c.held).length;
  return (
    <div className="panel">
      <p style={{ marginBottom: 12 }}>
        <b>
          {held} of {report.claims.length}
        </b>{" "}
        held on quarters the models never saw.
      </p>
      <table>
        <tbody>
          {report.claims.map((c) => (
            <tr key={c.id}>
              <td className={c.held ? "tick" : "miss"}>{c.held ? "Held" : "Missed"}</td>
              <td>{c.text}</td>
              <td className="r num">{Number(c.value.toPrecision(3))}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
