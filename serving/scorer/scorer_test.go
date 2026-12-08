package scorer

import (
	"bytes"
	"encoding/json"
	"math"
	"net/http"
	"net/http/httptest"
	"os"
	"sort"
	"strings"
	"testing"
	"time"
)

type fixtureRow struct {
	CustomerID string              `json:"customer_id"`
	Lapsed     bool                `json:"lapsed"`
	Features   []*float64          `json:"features"`
	PChurn     float64             `json:"p_churn"`
	PAbuse     float64             `json:"p_abuse"`
	PPayment   float64             `json:"p_payment"`
	Predicted  map[string]*float64 `json:"predicted"`
	Action     string              `json:"action"`
}

func load(t testing.TB) (*Bundle, []fixtureRow) {
	t.Helper()
	b, err := Load("../model/bundle.json.gz")
	if err != nil {
		t.Fatalf("load bundle: %v", err)
	}
	raw, err := os.ReadFile("../model/fixture.json")
	if err != nil {
		t.Fatal(err)
	}
	var fx struct {
		Version string       `json:"version"`
		Rows    []fixtureRow `json:"rows"`
	}
	if err := json.Unmarshal(raw, &fx); err != nil {
		t.Fatal(err)
	}
	if fx.Version != b.Version {
		t.Fatalf("fixture %s does not match bundle %s: re-run `sie export`", fx.Version, b.Version)
	}
	return b, fx.Rows
}

func request(b *Bundle, r fixtureRow) Request {
	f := map[string]float64{}
	for i, name := range b.Features {
		if r.Features[i] == nil {
			f[name] = math.NaN()
		} else {
			f[name] = *r.Features[i]
		}
	}
	return Request{CustomerID: r.CustomerID, DecisionWeek: "2026-W50", Lapsed: r.Lapsed, Features: f}
}

// The Go scorer must reproduce Python's probabilities, predicted values and chosen action for every fixture row.
func TestParityWithPython(t *testing.T) {
	b, rows := load(t)
	x := func(r fixtureRow) []float64 { v, _ := b.Vector(request(b, r).Features); return v }
	for _, r := range rows {
		d := b.Decide(request(b, r), false)
		churn := b.Models["churn"]
		if got := churn.Predict(x(r)); math.Abs(got-r.PChurn) > 1e-9 {
			t.Fatalf("%s churn: go %.12f python %.12f", r.CustomerID, got, r.PChurn)
		}
		if math.Abs(d.PAbuse-r.PAbuse) > 1e-9 || math.Abs(d.PPayment-r.PPayment) > 1e-9 {
			t.Fatalf("%s risk: go %.12f/%.12f python %.12f/%.12f", r.CustomerID, d.PAbuse, d.PPayment, r.PAbuse, r.PPayment)
		}
		for _, o := range d.Options {
			want := r.Predicted[o.Action]
			if (want == nil) != (o.Predicted == nil) {
				t.Fatalf("%s %s: allowed differs (python %v, go %v, blocked %q)", r.CustomerID, o.Action, want != nil, o.Predicted != nil, o.Blocked)
			}
			if want != nil && math.Abs(*want-*o.Predicted) > 1e-6 {
				t.Fatalf("%s %s: go %.9f python %.9f", r.CustomerID, o.Action, *o.Predicted, *want)
			}
		}
		if d.Action != r.Action {
			t.Fatalf("%s: go chose %s, python %s", r.CustomerID, d.Action, r.Action)
		}
	}
}

func TestConsentNeverReactivatesSilently(t *testing.T) {
	b, rows := load(t)
	for _, r := range rows {
		if !r.Lapsed {
			continue
		}
		for i := 0; i < 50; i++ {
			req := request(b, r)
			req.DecisionWeek = string(rune('a' + i))
			if d := b.Decide(req, true); d.Action == "winback_silent" {
				t.Fatalf("%s got a silent reactivation", r.CustomerID)
			}
		}
	}
}

func TestMissingFeaturesFallBackToNoOffer(t *testing.T) {
	b, rows := load(t)
	req := request(b, rows[0])
	delete(req.Features, "box_price")
	d := b.Decide(req, true)
	if d.Action != "none" || d.Fallback == "" {
		t.Fatalf("want fallback to none, got %+v", d)
	}
}

func TestExplorationPropensitiesAreExact(t *testing.T) {
	b, rows := load(t)
	explored := 0
	for _, r := range rows {
		d := b.Decide(request(b, r), true)
		allowed := 0
		for _, o := range d.Options {
			if o.Allowed {
				allowed++
			}
		}
		want := 1 - b.Exploration + b.Exploration/float64(allowed)
		if d.Action != d.Greedy {
			want = b.Exploration / float64(allowed)
			explored++
		}
		if math.Abs(d.Propensity-want) > 1e-12 {
			t.Fatalf("%s propensity %.6f want %.6f", r.CustomerID, d.Propensity, want)
		}
	}
	if explored == 0 {
		t.Fatal("exploration never fired on the fixture")
	}
}

func TestHTTPAndNoModelFallback(t *testing.T) {
	b, rows := load(t)
	for _, s := range []*Server{NewServer(b, true), NewServer(nil, true)} {
		ts := httptest.NewServer(s.Handler())
		body, _ := json.Marshal(request(b, rows[0]))
		res, err := http.Post(ts.URL+"/v1/decide", "application/json", bytes.NewReader(body))
		if err != nil {
			t.Fatal(err)
		}
		var d Decision
		_ = json.NewDecoder(res.Body).Decode(&d)
		res.Body.Close()
		if d.CustomerID != rows[0].CustomerID || d.Action == "" {
			t.Fatalf("bad decision %+v", d)
		}
		m, _ := http.Get(ts.URL + "/metrics")
		var sb strings.Builder
		buf := new(bytes.Buffer)
		_, _ = buf.ReadFrom(m.Body)
		sb.Write(buf.Bytes())
		m.Body.Close()
		if !strings.Contains(sb.String(), "sie_decisions_total") {
			t.Fatalf("metrics missing: %s", sb.String())
		}
		ts.Close()
	}
	bad, _ := http.NewRequest("POST", "/v1/decide", strings.NewReader("{"))
	rec := httptest.NewRecorder()
	NewServer(b, true).Handler().ServeHTTP(rec, bad)
	if rec.Code != http.StatusBadRequest {
		t.Fatalf("want 400, got %d", rec.Code)
	}
}

// p99 of a full decision (guard, 3 risk models, value models) must stay under 2 ms on one core.
func TestLatencyP99(t *testing.T) {
	b, rows := load(t)
	reqs := make([]Request, len(rows))
	for i, r := range rows {
		reqs[i] = request(b, r)
	}
	lat := make([]float64, 0, 3000)
	for i := 0; i < 3000; i++ {
		t0 := time.Now()
		b.Decide(reqs[i%len(reqs)], true)
		lat = append(lat, float64(time.Since(t0).Nanoseconds())/1e6)
	}
	sort.Float64s(lat)
	p99 := lat[int(0.99*float64(len(lat)-1))]
	t.Logf("decide p50 %.3f ms, p99 %.3f ms", lat[len(lat)/2], p99)
	if p99 > 2 {
		t.Fatalf("p99 %.3f ms over 2 ms", p99)
	}
}

func BenchmarkDecide(b *testing.B) {
	bd, rows := load(b)
	req := request(bd, rows[0])
	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		bd.Decide(req, true)
	}
}
