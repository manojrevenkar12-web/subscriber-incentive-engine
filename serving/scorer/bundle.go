// Package scorer serves the engine's decisions: LightGBM trees evaluated in Go from the exported bundle,
// the same guard as the Python policy, and logged propensities for off-policy evaluation.
package scorer

import (
	"compress/gzip"
	"encoding/json"
	"fmt"
	"io"
	"math"
	"os"
)

// Tree is one flattened LightGBM tree. Children >= 0 are node indices; < 0 are ^leaf.
type Tree struct {
	Root        int       `json:"root"`
	Feature     []int     `json:"feature"`
	Threshold   []float64 `json:"threshold"`
	Left        []int     `json:"left"`
	Right       []int     `json:"right"`
	DefaultLeft []bool    `json:"default_left"`
	Missing     []int     `json:"missing"` // 0 None, 1 Zero, 2 NaN
	Leaf        []float64 `json:"leaf"`
}

// Model is a boosted ensemble.
type Model struct {
	Kind  string `json:"kind"` // "binary" or "regression"
	Trees []Tree `json:"trees"`
}

// Action is one offer in the catalogue.
type Action struct {
	Name               string `json:"name"`
	ForActive          bool   `json:"for_active"`
	ForLapsed          bool   `json:"for_lapsed"`
	Discount           bool   `json:"discount"`
	SilentReactivation bool   `json:"silent_reactivation"`
}

// Guard holds the rules applied before any value model is consulted.
type Guard struct {
	AbuseThreshold   float64 `json:"abuse_threshold"`
	PaymentThreshold float64 `json:"payment_threshold"`
	MinGainEUR       float64 `json:"min_gain_eur"`
	EnforceConsent   bool    `json:"enforce_consent"`
}

// Bundle is everything the scorer needs, exported by `sie export`.
type Bundle struct {
	Version     string           `json:"version"`
	Features    []string         `json:"features"`
	Actions     []Action         `json:"actions"`
	Guard       Guard            `json:"guard"`
	Exploration float64          `json:"exploration"`
	Models      map[string]Model `json:"models"`
	index       map[string]int
}

// Load reads a gzipped bundle.
func Load(path string) (*Bundle, error) {
	f, err := os.Open(path)
	if err != nil {
		return nil, err
	}
	defer f.Close()
	zr, err := gzip.NewReader(f)
	if err != nil {
		return nil, err
	}
	raw, err := io.ReadAll(zr)
	if err != nil {
		return nil, err
	}
	var b Bundle
	if err := json.Unmarshal(raw, &b); err != nil {
		return nil, err
	}
	return &b, b.validate()
}

func (b *Bundle) validate() error {
	b.index = make(map[string]int, len(b.Features))
	for i, f := range b.Features {
		b.index[f] = i
	}
	for _, need := range []string{"abuse", "payment", "value_none"} {
		if _, ok := b.Models[need]; !ok {
			return fmt.Errorf("bundle %s: model %q missing", b.Version, need)
		}
	}
	for name, m := range b.Models {
		for i, t := range m.Trees {
			for _, f := range t.Feature {
				if f < 0 || f >= len(b.Features) {
					return fmt.Errorf("model %s tree %d: feature %d out of range", name, i, f)
				}
			}
		}
	}
	return nil
}

// Vector turns named features into the model's input order. Missing names become NaN.
func (b *Bundle) Vector(named map[string]float64) ([]float64, []string) {
	x := make([]float64, len(b.Features))
	var missing []string
	for i, f := range b.Features {
		v, ok := named[f]
		if !ok {
			v = math.NaN()
			missing = append(missing, f)
		}
		x[i] = v
	}
	return x, missing
}

func (t *Tree) eval(x []float64) float64 {
	n := t.Root
	for n >= 0 {
		v := x[t.Feature[n]]
		var left bool
		switch {
		case t.Missing[n] == 2 && math.IsNaN(v):
			left = t.DefaultLeft[n]
		case t.Missing[n] == 1 && (math.IsNaN(v) || v == 0):
			left = t.DefaultLeft[n]
		default:
			if math.IsNaN(v) { // missing_type None: LightGBM treats NaN as 0
				v = 0
			}
			left = v <= t.Threshold[n]
		}
		if left {
			n = t.Left[n]
		} else {
			n = t.Right[n]
		}
	}
	return t.Leaf[^n]
}

// Predict returns a probability for binary models and the raw sum for regression.
func (m *Model) Predict(x []float64) float64 {
	s := 0.0
	for i := range m.Trees {
		s += m.Trees[i].eval(x)
	}
	if m.Kind == "binary" {
		return 1 / (1 + math.Exp(-s))
	}
	return s
}
