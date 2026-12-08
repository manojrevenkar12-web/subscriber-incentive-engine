// Command scorer serves incentive decisions over HTTP from an exported bundle.
package main

import (
	"flag"
	"log/slog"
	"net/http"
	"os"
	"time"

	scorer "github.com/manojrevenkar12-web/subscriber-incentive-engine/serving/scorer"
)

func main() {
	path := flag.String("bundle", "../model/bundle.json.gz", "exported model bundle")
	addr := flag.String("addr", ":8080", "listen address")
	explore := flag.Bool("explore", true, "epsilon-greedy exploration with logged propensities")
	health := flag.Bool("healthcheck", false, "probe /healthz on -addr and exit (for container health checks)")
	flag.Parse()
	if *health {
		res, err := http.Get("http://localhost" + *addr + "/healthz")
		if err != nil || res.StatusCode != http.StatusOK {
			os.Exit(1)
		}
		os.Exit(0)
	}
	b, err := scorer.Load(*path)
	if err != nil {
		slog.Error("bundle not loaded; every request gets no offer", "err", err)
		b = nil
	} else {
		slog.Info("bundle loaded", "version", b.Version, "models", len(b.Models))
	}
	srv := &http.Server{Addr: *addr, Handler: scorer.NewServer(b, *explore).Handler(), ReadHeaderTimeout: 5 * time.Second}
	slog.Info("listening", "addr", *addr)
	if err := srv.ListenAndServe(); err != nil {
		slog.Error("server stopped", "err", err)
		os.Exit(1)
	}
}
