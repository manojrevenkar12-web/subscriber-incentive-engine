"""README dashboard and console data, generated from results/. Nothing in them is typed by hand."""

from __future__ import annotations

import json

from ..paths import ROOT

LABEL = {
    "no_offers": "No offers",
    "rules": "Status-quo rules (silent win-back)",
    "rules_compliant": "Status-quo rules, consent-compliant",
    "churn_targeting": "Top 30% churn score gets 30% off",
    "engine": "**Engine**",
    "engine_no_abuse": "No abuse model",
    "engine_no_payment": "No payment-risk model",
    "engine_myopic": "Optimise 4-week revenue, not 26-week margin",
    "engine_no_guard": "No consent guard (silent win-back allowed)",
}
MAIN = ["no_offers", "rules", "rules_compliant", "churn_targeting", "engine"]
ABLATIONS = ["engine", "engine_no_abuse", "engine_no_payment", "engine_myopic", "engine_no_guard"]
CANDIDATES = ["engine", "engine_no_abuse", "engine_myopic", "churn_targeting", "rules", "engine_no_guard"]


def eur(x: float) -> str:
    return ("−" if x < 0 else "") + f"€{abs(x):,.0f}"


def pct(x: float) -> str:
    return f"{100 * x:.0f}%"


ROWS = [
    ("26-week margin added per 1,000 customers vs no offers", lambda v: eur(v["incremental_per_1000"])),
    ("90% interval", lambda v: f"{eur(v['incremental_per_1000_lo'])} to {eur(v['incremental_per_1000_hi'])}"),
    ("Incentive spend per 1,000 customers", lambda v: eur(v["spend_per_1000"])),
    ("Share of spend wasted (no better than no offer)", lambda v: pct(v["wasted_share"])),
    ("Discounts paid to promo abusers per 1,000", lambda v: eur(v["abuser_spend_per_1000"])),
    ("Silent reactivations per 1,000 lapsed", lambda v: f"{v['violations_per_1000_lapsed']:.1f}"),
    ("Customers given an offer", lambda v: pct(v["offer_share"])),
    ("Active customers still subscribed at week 26", lambda v: f"{100 * v['retained_26w']:.1f}%"),
]


def scoreboard(d: dict) -> str:
    out = ["| | " + " | ".join(LABEL[c] for c in MAIN) + " |", "|---|" + "--:|" * len(MAIN)]
    for label, fmt in ROWS:
        out.append(f"| {label} | " + " | ".join(fmt(d[c]) for c in MAIN) + " |")
    return "\n".join(out)


def ablations(d: dict) -> str:
    base = d["engine"]["incremental_per_1000"]
    out = [
        "| Changed from the engine | Margin added / 1,000 | vs engine | Paid to abusers / 1,000 "
        "| Silent reactivations / 1,000 lapsed | 4-week revenue / 1,000 |",
        "|---|--:|--:|--:|--:|--:|",
    ]
    for k in ABLATIONS:
        v = d[k]
        rel = "–" if k == "engine" else f"{100 * (v['incremental_per_1000'] / base - 1):+.0f}%"
        out.append(
            f"| {LABEL[k]} | {eur(v['incremental_per_1000'])} | {rel} | {eur(v['abuser_spend_per_1000'])} | "
            f"{v['violations_per_1000_lapsed']:.1f} | {eur(v['early_revenue_per_1000'])} |"
        )
    return "\n".join(out)


def gate_table(g: dict, n: int) -> str:
    out = [
        f"| Candidate vs {LABEL[g['incumbent']].lower()} | True gain €/customer | DR estimate €/customer | Shipped | Should have shipped |",
        "|---|--:|--:|--:|--:|",
    ]
    for c in CANDIDATES:
        p = g["per_candidate"][c]
        out.append(f"| {LABEL[c].replace('**', '')} | {p['truth_vs_incumbent']:+.2f} | {p['dr_vs_incumbent']:+.2f} | {p['shipped']}/{n} | {p['should']}/{n} |")
    return "\n".join(out)


def _val(v: float) -> str:
    return f"{v:,.0f}".replace("-", "−") if abs(v) >= 100 else f"{v:.3g}".replace("-", "−")


def claims_table(claims: list[dict]) -> str:
    out = ["| | Claim (written before the held-out run) | Bar | Held-out value |", "|---|---|--:|--:|"]
    for c in claims:
        parts = ([f"≥ {c['min']:g}"] if "min" in c else []) + ([f"≤ {c['max']:g}"] if "max" in c else [])
        bar = " and ".join(parts)
        out.append(f"| {'✅' if c['held'] else '❌ missed'} | {c['text']} | {bar} | {_val(c['value'])} |")
    return "\n".join(out)


def render() -> None:
    res = ROOT / "results"
    dev = json.loads((res / "dev.json").read_text())
    hp = res / "heldout.json"
    held = json.loads(hp.read_text()) if hp.exists() else None
    src = held or dev
    s = src["summary"]
    d = s["designs"]
    n = len(src["seeds"])
    claims = held["claims"] if held else []
    e, rc = d["engine"], d["rules_compliant"]
    vals = {
        "SOURCE": (
            f"held-out seeds {', '.join(map(str, src['seeds']))}, with a price rise and an abuse wave the models never saw"
            if held
            else f"dev seeds {', '.join(map(str, src['seeds']))} (held-out not run yet)"
        ),
        "ENGINE": eur(e["incremental_per_1000"]),
        "RULES": eur(d["rules"]["incremental_per_1000"]),
        "VS_COMPLIANT": eur(e["incremental_per_1000"] - rc["incremental_per_1000"]),
        "ORACLE_SHARE": pct(s["engine_share_of_oracle"]),
        "ORACLE": eur(s["oracle_incremental_per_1000"]),
        "ABUSE_X": f"{d['engine_no_abuse']['abuser_spend_per_1000'] / max(e['abuser_spend_per_1000'], 1e-9):.1f}×",
        "MYOPIC": f"{100 * (1 - d['engine_myopic']['incremental_per_1000'] / e['incremental_per_1000']):.0f}%",
        "MYOPIC_EARLY": eur(1000 * s["ab"]["shortcuts"]["engine_myopic"]["early_revenue_vs_engine"]),
        "MYOPIC_TRUE": eur(1000 * s["ab"]["shortcuts"]["engine_myopic"]["true_margin_vs_engine"]),
        "SILENT": f"{d['rules']['violations_per_1000_lapsed']:.0f}",
        "CHURN_ABUSER": eur(d["churn_targeting"]["abuser_spend_per_1000"]),
        "GUARD_GAIN": f"{100 * (d['engine_no_guard']['incremental_per_1000'] / e['incremental_per_1000'] - 1):.0f}%",
        "GUARD_SILENT": f"{d['engine_no_guard']['violations_per_1000_lapsed']:.0f}",
        "SCOREBOARD": scoreboard(d),
        "ABLATIONS": ablations(d),
        "GATE": gate_table(s["gate"], n),
        "GATE_CORRECT": f"{s['gate']['correct']}/{s['gate']['calls']}",
        "GATE_WRONG": str(s["gate"]["wrong_ships"]),
        "GATE_MISSED": str(s["gate"]["missed_ships"]),
        "ERR_DR": f"€{s['ope_abs_error']['dr']:.2f}",
        "ERR_IPS": f"€{s['ope_abs_error']['ips']:.2f}",
        "ERR_SNIPS": f"€{s['ope_abs_error']['snips']:.2f}",
        "ERR_DM": f"€{s['ope_abs_error']['dm']:.2f}",
        "AB_COVERS": f"{s['ab']['covers']}/{s['ab']['worlds']}",
        "AB_OBS": f"€{s['ab']['observed']:.2f}",
        "AB_TRUTH": f"€{s['ab']['truth']:.2f}",
        "DRIFT": f"{s['drift']['alarms']}/{n}",
        "DRIFT_FEATURES": ", ".join(f"`{f}`" for f in s["drift"]["features_alarmed"]) or "none",
        "MSG_BEFORE": f"{s['messages']['shipped_defects_without_gate_per_1000']:.0f}",
        "MSG_AFTER": f"{s['messages']['shipped_defects_with_gate_per_1000']:.1f}",
        "MSG_BLOCKED": f"{s['messages']['good_blocked_per_1000']:.1f}",
        "PARITY": f"{s['parity_mismatches']} of {s['parity_values']:,}",
        "AUC": f"churn {s['quality']['churn_auc']:.3f}, abuse {s['quality']['abuse_auc']:.3f}, payment {s['quality']['payment_auc']:.3f}",
        "CLAIMS": claims_table(claims) if claims else "_Held-out not run yet._",
        "CLAIMS_HELD": f"{sum(c['held'] for c in claims)}/{len(claims)}" if claims else "–",
        "DEV_HASH": dev["hash"],
    }
    meta_p = ROOT / "serving" / "model" / "meta.json"
    vals["BUNDLE"] = json.loads(meta_p.read_text())["version"] if meta_p.exists() else "not exported"
    text = (ROOT / "docs" / "README.template.md").read_text()
    for k, v in vals.items():
        text = text.replace("{{" + k + "}}", v)
    (ROOT / "README.md").write_text(text)
    console = {
        "source": "heldout" if held else "dev",
        "seeds": src["seeds"],
        "summary": s,
        "claims": claims,
        "labels": {k: v.replace("**", "") for k, v in LABEL.items()},
        "worlds": [
            {
                "seed": w["seed"],
                "designs": {
                    k: {
                        m: w["designs"][k][m]
                        for m in ("incremental_per_1000", "wasted_share", "offer_share", "mix", "abuser_spend_per_1000", "violations_per_1000_lapsed")
                    }
                    for k in w["designs"]
                },
                "drift": w["drift"],
                "ab": w["ab"],
            }
            for w in src["worlds"]
        ],
    }
    out = ROOT / "web" / "public" / "data"
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.json").write_text(json.dumps(console, indent=1, sort_keys=True) + "\n")
    fx = ROOT / "serving" / "model" / "fixture.json"
    if fx.exists():
        rows = json.loads(fx.read_text())["rows"]

        def first(pred, k=1):
            return [r for r in rows if pred(r)][:k]

        sample = (
            first(lambda r: r["action"] == "disc15x3")
            + first(lambda r: r["action"] == "disc30x2")
            + first(lambda r: r["action"] == "pause", 2)
            + first(lambda r: r["action"] == "winback_optin", 2)
            + first(lambda r: r["action"] == "none" and not r["lapsed"] and r["p_abuse"] > 0.5)
            + first(lambda r: r["action"] == "none" and r["p_payment"] > 0.4)
            + first(lambda r: r["action"] == "none" and r["lapsed"] and r["p_payment"] <= 0.4)
        )
        from ..features.schema import FEATURES

        oi = FEATURES.index("marketing_optout")
        keep = ("customer_id", "lapsed", "p_churn", "p_abuse", "p_payment", "predicted", "action")
        dec = [{**{k: r[k] for k in keep}, "optout": bool(r["features"][oi])} for r in sample]
        (out / "decisions.json").write_text(json.dumps({"rows": dec}, indent=1) + "\n")
