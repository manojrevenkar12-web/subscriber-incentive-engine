package scorer

import (
	"encoding/json"
	"fmt"
	"log/slog"
	"net/http"
	"sort"
	"strings"
	"sync"
	"sync/atomic"
	"time"
)

// Server is the HTTP front of the scorer. If no bundle is loaded every request gets "none": the safe default
// for an incentive engine is to offer nothing.
type Server struct {
	bundle  atomic.Pointer[Bundle]
	Explore bool

	mu       sync.Mutex
	actions  map[string]int
	fallback int
	lat      []float64 // recent latencies in ms, ring buffer
	next     int
}

// NewServer wraps a bundle (nil is allowed).
func NewServer(b *Bundle, explore bool) *Server {
	s := &Server{Explore: explore, actions: map[string]int{}, lat: make([]float64, 0, 4096)}
	if b != nil {
		s.bundle.Store(b)
	}
	return s
}

// Swap replaces the bundle without dropping requests.
func (s *Server) Swap(b *Bundle) { s.bundle.Store(b) }

func (s *Server) record(action string, fallback bool, ms float64) {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.actions[action]++
	if fallback {
		s.fallback++
	}
	if len(s.lat) < cap(s.lat) {
		s.lat = append(s.lat, ms)
	} else {
		s.lat[s.next] = ms
		s.next = (s.next + 1) % cap(s.lat)
	}
}

// Handler routes /v1/decide, /healthz and /metrics.
func (s *Server) Handler() http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("POST /v1/decide", s.decide)
	mux.HandleFunc("GET /healthz", func(w http.ResponseWriter, _ *http.Request) {
		b := s.bundle.Load()
		w.Header().Set("content-type", "application/json")
		if b == nil {
			w.WriteHeader(http.StatusServiceUnavailable)
			_, _ = w.Write([]byte(`{"status":"no model, offering nothing"}`))
			return
		}
		_ = json.NewEncoder(w).Encode(map[string]string{"status": "ok", "model_version": b.Version})
	})
	mux.HandleFunc("GET /metrics", s.metrics)
	return mux
}

func (s *Server) decide(w http.ResponseWriter, r *http.Request) {
	t0 := time.Now()
	var req Request
	if err := json.NewDecoder(http.MaxBytesReader(w, r.Body, 1<<16)).Decode(&req); err != nil || req.CustomerID == "" {
		http.Error(w, `{"error":"body must be JSON with customer_id, lapsed and features"}`, http.StatusBadRequest)
		return
	}
	var d Decision
	if b := s.bundle.Load(); b == nil {
		d = Decision{CustomerID: req.CustomerID, Action: "none", Greedy: "none", Propensity: 1, Fallback: "no model loaded: no offer"}
	} else {
		d = b.Decide(req, s.Explore)
	}
	ms := float64(time.Since(t0).Microseconds()) / 1000
	s.record(d.Action, d.Fallback != "", ms)
	slog.Info("decision", "customer_id", d.CustomerID, "action", d.Action, "propensity", d.Propensity, "fallback", d.Fallback, "ms", ms)
	w.Header().Set("content-type", "application/json")
	_ = json.NewEncoder(w).Encode(d)
}

func (s *Server) metrics(w http.ResponseWriter, _ *http.Request) {
	s.mu.Lock()
	defer s.mu.Unlock()
	var sb strings.Builder
	sb.WriteString("# TYPE sie_decisions_total counter\n")
	keys := make([]string, 0, len(s.actions))
	for k := range s.actions {
		keys = append(keys, k)
	}
	sort.Strings(keys)
	for _, k := range keys {
		fmt.Fprintf(&sb, "sie_decisions_total{action=%q} %d\n", k, s.actions[k])
	}
	fmt.Fprintf(&sb, "# TYPE sie_fallbacks_total counter\nsie_fallbacks_total %d\n", s.fallback)
	if len(s.lat) > 0 {
		c := append([]float64(nil), s.lat...)
		sort.Float64s(c)
		fmt.Fprintf(&sb, "# TYPE sie_decide_latency_ms gauge\nsie_decide_latency_ms{quantile=\"0.5\"} %.3f\nsie_decide_latency_ms{quantile=\"0.99\"} %.3f\n",
			c[len(c)/2], c[int(float64(len(c)-1)*0.99)])
	}
	_, _ = w.Write([]byte(sb.String()))
}
