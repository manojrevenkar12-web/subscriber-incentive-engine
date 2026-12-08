export type Interval = { mean: number; lo: number; hi: number };

export type DesignSummary = {
  incremental_per_1000: number;
  incremental_per_1000_lo: number;
  incremental_per_1000_hi: number;
  spend_per_1000: number;
  wasted_share: number;
  abuser_spend_per_1000: number;
  violations_per_1000_lapsed: number;
  offer_share: number;
  early_revenue_per_1000: number;
  mix: Record<string, number>;
};

export type WorldDesign = {
  incremental_per_1000: Interval;
  wasted_share: number;
  offer_share: number;
  abuser_spend_per_1000: number;
  violations_per_1000_lapsed: number;
  mix: Record<string, number>;
};

export type Candidate = { shipped: number; should: number; truth_vs_incumbent: number; dr_vs_incumbent: number };

export type Claim = { id: string; text: string; held: boolean; value: number; min?: number; max?: number };

export type Report = {
  source: "dev" | "heldout";
  seeds: number[];
  labels: Record<string, string>;
  claims: Claim[];
  summary: {
    designs: Record<string, DesignSummary>;
    oracle_incremental_per_1000: number;
    engine_share_of_oracle: number;
    gate: { incumbent: string; calls: number; correct: number; wrong_ships: number; missed_ships: number; per_candidate: Record<string, Candidate> };
    ope_abs_error: Record<"dr" | "ips" | "snips" | "dm", number>;
    ab: { covers: number; worlds: number; observed: number; truth: number };
    drift: { alarms: number; features_alarmed: string[] };
    messages: { shipped_defects_without_gate_per_1000: number; shipped_defects_with_gate_per_1000: number };
    parity_mismatches: number;
    parity_values: number;
  };
  worlds: { seed: number; designs: Record<string, WorldDesign> }[];
};

export type DecisionRow = {
  customer_id: string;
  lapsed: boolean;
  p_churn: number;
  p_abuse: number;
  p_payment: number;
  predicted: Record<string, number | null>;
  action: string;
  optout: boolean;
};
