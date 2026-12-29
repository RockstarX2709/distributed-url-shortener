import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  Activity,
  ArrowRight,
  BarChart3,
  Database,
  KeyRound,
  Lock,
  ShieldCheck,
  Zap,
} from "lucide-react";
import { api } from "../lib/api";
import { useAuth } from "../context/AuthContext";
import type { HealthStatus } from "../types/api";

export function LandingPage() {
  const { user } = useAuth();
  const [health, setHealth] = useState<HealthStatus | null>(null);

  useEffect(() => {
    api
      .getHealth()
      .then(setHealth)
      .catch(() => setHealth(null));
  }, []);

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 flex flex-col">
      <header className="border-b border-slate-800/80 bg-slate-950/80 backdrop-blur sticky top-0 z-30">
        <div className="mx-auto flex h-16 max-w-7xl items-center justify-between px-4 sm:px-8">
          <Link to="/" className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-brand-600 text-white">
              <Zap className="h-5 w-5" />
            </div>
            <span className="text-lg font-bold tracking-tight text-white">ShortScale</span>
          </Link>

          <div className="flex items-center gap-3">
            {health && (
              <span className="hidden sm:inline-flex items-center gap-2 rounded-full border border-slate-800 bg-slate-900 px-3 py-1 text-xs text-slate-300">
                <span
                  className={`h-2 w-2 rounded-full ${
                    health.status === "healthy"
                      ? "bg-emerald-400"
                      : health.status === "degraded"
                      ? "bg-amber-400"
                      : "bg-rose-500"
                  }`}
                />
                System {health.status}
              </span>
            )}
            {user ? (
              <Link
                to="/dashboard"
                className="inline-flex items-center gap-2 rounded-xl bg-brand-600 px-4 py-2 text-sm font-semibold text-white hover:bg-brand-500 transition-colors"
              >
                Go to Dashboard
                <ArrowRight className="h-4 w-4" />
              </Link>
            ) : (
              <>
                <Link
                  to="/auth"
                  className="rounded-xl px-4 py-2 text-sm font-medium text-slate-300 hover:text-white"
                >
                  Sign In
                </Link>
                <Link
                  to="/auth?mode=register"
                  className="inline-flex items-center gap-2 rounded-xl bg-brand-600 px-4 py-2 text-sm font-semibold text-white hover:bg-brand-500 transition-colors"
                >
                  Get Started
                  <ArrowRight className="h-4 w-4" />
                </Link>
              </>
            )}
          </div>
        </div>
      </header>

      <main className="flex-1">
        <section className="relative overflow-hidden py-20 sm:py-28">
          <div className="mx-auto max-w-5xl px-4 sm:px-8 text-center">
            <div className="inline-flex items-center gap-2 rounded-full border border-brand-500/30 bg-brand-500/10 px-3.5 py-1 text-xs font-medium text-brand-100 mb-6">
              <Activity className="h-3.5 w-3.5 text-brand-400" />
              Redis Cache-Aside · PostgreSQL Persistence · Redis Streams Analytics
            </div>

            <h1 className="text-4xl sm:text-6xl font-bold tracking-tight text-white leading-tight">
              Production-Grade Distributed URL Shortener
            </h1>
            <p className="mx-auto mt-6 max-w-2xl text-base sm:text-lg text-slate-400">
              Sub-millisecond cache-aside redirects, collision-safe Base62 sequence encoding,
              automatic PostgreSQL failover, privacy-preserving click analytics, and scoped API keys.
            </p>

            <div className="mt-10 flex flex-wrap items-center justify-center gap-4">
              <Link
                to={user ? "/create" : "/auth?mode=register"}
                className="inline-flex items-center gap-2 rounded-xl bg-brand-600 px-6 py-3.5 text-sm font-semibold text-white shadow-lg shadow-brand-600/25 hover:bg-brand-500 transition-all"
              >
                {user ? "Shorten a Link" : "Start Free Workspace"}
                <ArrowRight className="h-4 w-4" />
              </Link>
              <Link
                to={user ? "/dashboard" : "/auth"}
                className="inline-flex items-center gap-2 rounded-xl border border-slate-700 bg-slate-900 px-6 py-3.5 text-sm font-semibold text-slate-200 hover:bg-slate-800 transition-all"
              >
                {user ? "Open Analytics Dashboard" : "Sign In to Console"}
              </Link>
            </div>
          </div>
        </section>

        <section className="border-t border-slate-800/80 bg-slate-900/40 py-16">
          <div className="mx-auto max-w-7xl px-4 sm:px-8">
            <div className="grid gap-6 sm:grid-cols-2 lg:grid-cols-3">
              {[
                {
                  icon: Zap,
                  title: "Cache-Aside + Circuit Breaker",
                  desc: "Hot links resolve directly from Redis with stampede locks and automatic fallback to PostgreSQL if Redis is unreachable.",
                },
                {
                  icon: Database,
                  title: "Collision-Safe Base62 Engine",
                  desc: "Monotonic PostgreSQL sequence with bijective permutation guarantees unique 6-character Base62 slugs under high concurrency.",
                },
                {
                  icon: BarChart3,
                  title: "Async Stream Analytics",
                  desc: "Clicks publish to Redis Streams and persist idempotently via consumer groups with HyperLogLog unique visitor estimation.",
                },
                {
                  icon: ShieldCheck,
                  title: "URL & SSRF Protection",
                  desc: "Blocks javascript:, data:, file: schemes, embedded credentials, loopback/private IPs, and redirect self-loops.",
                },
                {
                  icon: KeyRound,
                  title: "Hashed Scoped API Keys",
                  desc: "Programmatic link creation and analytics via HMAC-SHA256 hashed API keys with expiration and instant revocation.",
                },
                {
                  icon: Lock,
                  title: "Distributed Rate Limiting",
                  desc: "Redis-backed sliding rate limits protect auth, write, and redirect paths with graceful local fallback.",
                },
              ].map((feat) => {
                const Icon = feat.icon;
                return (
                  <div
                    key={feat.title}
                    className="rounded-2xl border border-slate-800 bg-slate-900/70 p-6"
                  >
                    <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-brand-600/20 text-brand-400">
                      <Icon className="h-5 w-5" />
                    </div>
                    <h3 className="mt-4 text-base font-semibold text-white">{feat.title}</h3>
                    <p className="mt-2 text-sm text-slate-400 leading-relaxed">{feat.desc}</p>
                  </div>
                );
              })}
            </div>
          </div>
        </section>
      </main>

      <footer className="border-t border-slate-800/80 py-6 text-center text-xs text-slate-500">
        ShortScale Distributed URL Shortener · FastAPI, PostgreSQL, Redis Streams, React &amp; TypeScript
      </footer>
    </div>
  );
}
