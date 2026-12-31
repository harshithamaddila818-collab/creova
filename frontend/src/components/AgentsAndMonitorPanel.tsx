"use client";

import React from "react";
import { Activity, BarChart3, Bot } from "lucide-react";
import { AnalyticsSummary, CreovaLog } from "@/lib/api";

interface AgentsAndMonitorPanelProps {
  analytics: AnalyticsSummary;
  logs: CreovaLog[];
}

const CREOVA_AGENTS = [
  { name: "Content Intake Agent", role: "Receives images, videos, text & batches" },
  { name: "Content Adaptation Agent", role: "Prepares Instagram & LinkedIn versions" },
  { name: "Caption Agent", role: "Creates captions, hashtags & Reel scripts" },
  { name: "Media Agent", role: "Validates media formats & paths" },
  { name: "Scheduling Agent", role: "Manages daily, weekly & IST queue slots" },
  { name: "Publishing Agent", role: "Dispatches via official platform APIs" },
  { name: "Monitoring Agent", role: "Tracks status & retries safely with idempotency" },
  { name: "Analytics Agent", role: "Computes queue health & recommendations" },
];

export function AgentsAndMonitorPanel({ analytics, logs }: AgentsAndMonitorPanelProps) {
  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
      <section className="lg:col-span-5 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm space-y-4">
        <div className="flex items-center gap-2">
          <Bot className="h-4 w-4 text-indigo-600" />
          <h2 className="text-base font-semibold text-slate-900">CREOVA Multi-Agent Architecture</h2>
        </div>
        <div className="divide-y divide-slate-100">
          {CREOVA_AGENTS.map((ag) => (
            <div key={ag.name} className="py-2 flex items-center justify-between gap-2 text-xs">
              <span className="font-semibold text-slate-800">{ag.name}</span>
              <span className="text-slate-500 text-right">{ag.role}</span>
            </div>
          ))}
        </div>

        <div className="rounded-xl bg-slate-50 border border-slate-200 p-3.5 space-y-2">
          <div className="flex items-center gap-1.5 text-xs font-semibold text-slate-800">
            <BarChart3 className="h-3.5 w-3.5 text-indigo-600" />
            Analytics Recommendations
          </div>
          {analytics.recommendations.length === 0 ? (
            <p className="text-xs text-slate-600">All scheduled queues are healthy.</p>
          ) : (
            <ul className="space-y-1 text-xs text-slate-600 list-disc pl-4">
              {analytics.recommendations.map((rec, i) => (
                <li key={i}>{rec}</li>
              ))}
            </ul>
          )}
        </div>
      </section>

      <section className="lg:col-span-7 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm space-y-4">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Activity className="h-4 w-4 text-indigo-600" />
            <h2 className="text-base font-semibold text-slate-900">Monitoring & Notifications Feed</h2>
          </div>
          <span className="text-xs text-slate-400">Latest {logs.length} events</span>
        </div>

        {logs.length === 0 ? (
          <p className="text-xs text-slate-500">No agent events logged yet.</p>
        ) : (
          <div className="space-y-2 max-h-[380px] overflow-y-auto pr-1">
            {logs.map((log) => {
              const badgeColor =
                log.level === "success"
                  ? "bg-emerald-50 text-emerald-700 border-emerald-200"
                  : log.level === "error"
                  ? "bg-rose-50 text-rose-700 border-rose-200"
                  : log.level === "warning"
                  ? "bg-amber-50 text-amber-800 border-amber-200"
                  : "bg-slate-100 text-slate-700 border-slate-200";
              return (
                <div
                  key={log.id}
                  className="rounded-xl border border-slate-100 bg-slate-50/70 px-3.5 py-2.5 flex items-start justify-between gap-3 text-xs"
                >
                  <div className="space-y-0.5">
                    <div className="flex items-center gap-2">
                      <span className={`rounded px-1.5 py-0.5 text-[10px] font-semibold border ${badgeColor}`}>
                        {log.agent_name}
                      </span>
                      <span className="text-[11px] text-slate-400">{log.created_at}</span>
                    </div>
                    <p className="text-slate-700">{log.message}</p>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </section>
    </div>
  );
}
