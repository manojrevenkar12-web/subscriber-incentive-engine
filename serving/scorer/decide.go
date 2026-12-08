package scorer

import (
	"hash/fnv"
	"math"
)

// Request is one customer at decision time.
type Request struct {
	CustomerID   string             `json:"customer_id"`
	DecisionWeek string             `json:"decision_week"`
	Lapsed       bool               `json:"lapsed"`
	Features     map[string]float64 `json:"features"`
}

// Option is one action with its predicted value and whether the guard allowed it.
type Option struct {
	Action    string   `json:"action"`
	Allowed   bool     `json:"allowed"`
	Predicted *float64 `json:"predicted_margin_eur,omitempty"`
	Blocked   string   `json:"blocked_by,omitempty"`
}

// Decision is what the scorer returns and logs.
type Decision struct {
	CustomerID string   `json:"customer_id"`
	Action     string   `json:"action"`
	Greedy     string   `json:"greedy_action"`
	Propensity float64  `json:"propensity"`
	Explored   bool     `json:"explored"`
	PAbuse     float64  `json:"p_abuse"`
	PPayment   float64  `json:"p_payment"`
	GainEUR    float64  `json:"expected_gain_eur"`
	Options    []Option `json:"options"`
	Fallback   string   `json:"fallback,omitempty"`
	Version    string   `json:"model_version"`
}

// Decide applies the guard, scores the allowed actions and picks the best one if it beats no offer by the minimum
// gain. With exploration on, a hash of customer and week picks a uniform allowed action with probability epsilon,
// so the choice is reproducible and its propensity is exact.
func (b *Bundle) Decide(r Request, explore bool) Decision {
	x, missing := b.Vector(r.Features)
	d := Decision{CustomerID: r.CustomerID, Version: b.Version}
	if len(missing) > 0 {
		d.Action, d.Greedy, d.Propensity = "none", "none", 1
		d.Fallback = "missing features: no offer"
		return d
	}
	abuse, pay := b.Models["abuse"], b.Models["payment"]
	d.PAbuse, d.PPayment = abuse.Predict(x), pay.Predict(x)
	g := b.Guard
	optout := x[b.index["marketing_optout"]] > 0.5

	base := math.NaN()
	if m, ok := b.Models["value_none"]; ok {
		base = m.Predict(x)
	}
	best, bestGain := "none", 0.0
	var allowed []string
	for _, a := range b.Actions {
		o := Option{Action: a.Name}
		switch {
		case r.Lapsed && !a.ForLapsed, !r.Lapsed && !a.ForActive:
			o.Blocked = "not offered to this segment"
		case a.Name == "none":
		case optout:
			o.Blocked = "opted out of marketing"
		case g.EnforceConsent && a.SilentReactivation:
			o.Blocked = "consent: reactivates without opt-in"
		case a.Discount && !r.Lapsed && d.PAbuse > g.AbuseThreshold:
			o.Blocked = "abuse risk: no discount"
		case a.Discount && d.PPayment > g.PaymentThreshold:
			o.Blocked = "payment risk: card update, no discount"
		}
		m, has := b.Models["value_"+a.Name]
		if o.Blocked == "" && !has {
			o.Blocked = "no value model"
		}
		if o.Blocked == "" {
			o.Allowed = true
			v := m.Predict(x)
			o.Predicted = &v
			allowed = append(allowed, a.Name)
			if a.Name != "none" && v-base >= g.MinGainEUR && v-base > bestGain {
				best, bestGain = a.Name, v-base
			}
		}
		d.Options = append(d.Options, o)
	}
	d.Greedy, d.Action, d.GainEUR = best, best, bestGain
	eps := 0.0
	if explore {
		eps = b.Exploration
	}
	k := float64(len(allowed))
	d.Propensity = 1 - eps + eps/k
	if eps > 0 && k > 1 {
		u := unit(r.CustomerID + "|" + r.DecisionWeek + "|explore")
		if u < eps {
			d.Action = allowed[int(unit(r.CustomerID+"|"+r.DecisionWeek+"|pick")*k)%len(allowed)]
			d.Explored = d.Action != best
			if d.Action != best {
				d.Propensity = eps / k
			}
		}
	}
	return d
}

func unit(s string) float64 {
	h := fnv.New64a()
	_, _ = h.Write([]byte(s))
	return float64(h.Sum64()>>11) / float64(uint64(1)<<53)
}
