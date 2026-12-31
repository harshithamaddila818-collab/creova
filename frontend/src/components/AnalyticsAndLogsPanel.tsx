"use client";

import React from "react";
import { Activity, BarChart3, Bell, Bot, CheckCheck, History, Lightbulb } from "lucide-react";
import {
  AgentExecutionLog,
  AnalyticsSummary,
  NotificationItem,
  PublishingLogItem,
  UserPreferences,
  creovaApi,
} from "@/lib/api";

interface AnalyticsAndLogsPanelProps {
  analytics: AnalyticsSummary;
  preferences: UserPreferences | null | undefined;
  publishingLogs: PublishingLogItem[];
  agentExecutionLogs: AgentExecutionLog[];
  notifications: NotificationItem[];
  onUpdated: () => Promise<void>;
  onToast: (msg: string, tone?: "success" | "error") => void;
}

const MULTI_AGENTS = [
  { name: "Master Orchestrator Agent", role: "Controls end-to-end daily workflow & recovery" },
  { name: "Niche Understanding Agent", role: "Builds persistent niche profile & boundaries" },
  { name: "Trend Intelligence Agent", role: "Researches relevant trends from permitted feeds" },
  { name: "Content Planning Agent", role: "Creates varied daily/weekly plans without repeats" },
  { name: "Instagram Strategy Agent", role: "Hooks, Reels scripts, carousels, hashtags & CTAs" },
  { name: "LinkedIn Strategy Agent", role: "Professional insights, stories & industry posts" },
  { name: "Content Quality Agent", role: "Checks relevance, claims, media & duplicates" },
  { name: "Approval Agent", role: "Manages custom approval windows & fallbacks" },
  { name: "Publishing Agent", role: "Official Meta/LinkedIn/Publora & Sandbox dispatch" },
  { name: "Analytics Agent", role: "Tracks delivery, reach & engagement records" },
  { name: "Optimization Agent", role: "Refines future strategy from performance" },
];

export function AnalyticsAndLogsPanel({
  analytics,
  preferences,
  publishingLogs,
  agentExecutionLogs,
  notifications,
  onUpdated,
  onToast,
}: AnalyticsAndLogsPanelProps) {
  const maxStatusCount = Math.max(1, ...Object.values(analytics.by_status || { scheduled: 1 }));
  const maxPlatformCount = Math.max(1, ...Object.values(analytics.by_platform || { instagram: 1 }));

  const handleMarkAllRead = async () => {
    try {
      await creovaApi.markAllNotificationsRead();
      onToast("Marked all notifications as read.", "success");
      await onUpdated();
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Failed to mark read", "error");
    }
  };

  return (
    <div className="space-y-6">
      {/* Analytics Charts & AI Strategy Recommendations */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <section className="lg:col-span-7 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm space-y-5">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <BarChart3 className="h-4 w-4 text-indigo-600" />
              <h2 className="text-base font-semibold text-slate-900">Performance & Pipeline Analytics</h2>
            </div>
            <span className="text-xs font-semibold text-emerald-700 bg-emerald-50 border border-emerald-200 rounded-full px-2.5 py-0.5">
              {analytics.success_rate_pct}% Dispatch Reliability
            </span>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-5">
            <div className="space-y-2.5">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500">By Post Status</h3>
              {Object.entries(analytics.by_status || {}).length === 0 ? (
                <p className="text-xs text-slate-400">No posts recorded yet.</p>
              ) : (
                Object.entries(analytics.by_status).map(([st, count]) => (
                  <div key={st} className="space-y-1">
                    <div className="flex justify-between text-xs">
                      <span className="capitalize font-medium text-slate-700">{st.replace("_", " ")}</span>
                      <span className="font-semibold text-slate-900">{count}</span>
                    </div>
                    <div className="h-2 rounded-full bg-slate-100 overflow-hidden">
                      <div
                        className="h-full rounded-full bg-indigo-600"
                        style={{ width: `${Math.round((count / maxStatusCount) * 100)}%` }}
                      />
                    </div>
                  </div>
                ))
              )}
            </div>

            <div className="space-y-2.5">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500">By Platform</h3>
              {Object.entries(analytics.by_platform || {}).length === 0 ? (
                <p className="text-xs text-slate-400">No platform posts yet.</p>
              ) : (
                Object.entries(analytics.by_platform).map(([plat, count]) => (
                  <div key={plat} className="space-y-1">
                    <div className="flex justify-between text-xs">
                      <span className="capitalize font-medium text-slate-700">{plat}</span>
                      <span className="font-semibold text-slate-900">{count}</span>
                    </div>
                    <div className="h-2 rounded-full bg-slate-100 overflow-hidden">
                      <div
                        className={`h-full rounded-full ${plat === "instagram" ? "bg-pink-500" : "bg-sky-600"}`}
                        style={{ width: `${Math.round((count / maxPlatformCount) * 100)}%` }}
                      />
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>
        </section>

        <section className="lg:col-span-5 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm space-y-4">
          <div className="flex items-center gap-2">
            <Lightbulb className="h-4 w-4 text-amber-500" />
            <h2 className="text-base font-semibold text-slate-900">AI Strategy Recommendations</h2>
          </div>

          {preferences?.niche_profile_json?.pillars && (
            <div className="rounded-xl bg-indigo-50/60 border border-indigo-100 p-3 space-y-1.5">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-indigo-800">
                Active Niche Pillars ({preferences.niche})
              </div>
              <ul className="text-xs text-slate-700 list-disc pl-4 space-y-0.5">
                {preferences.niche_profile_json.pillars.map((p, i) => (
                  <li key={i}>{p}</li>
                ))}
              </ul>
            </div>
          )}

          <ul className="space-y-2 text-xs text-slate-700">
            {analytics.recommendations.map((rec, i) => (
              <li key={i} className="rounded-xl border border-slate-100 bg-slate-50 px-3 py-2">
                {rec}
              </li>
            ))}
          </ul>
        </section>
      </div>

      {/* Publishing History */}
      <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm space-y-4">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <History className="h-4 w-4 text-indigo-600" />
            <h2 className="text-base font-semibold text-slate-900">Publishing History & Delivery Audit</h2>
          </div>
          <span className="text-xs text-slate-400">{publishingLogs.length} dispatch records</span>
        </div>

        {publishingLogs.length === 0 ? (
          <p className="text-xs text-slate-500">No publishing dispatches recorded yet.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-200 text-slate-500">
                <tr>
                  <th className="py-2 pr-3">Item</th>
                  <th className="py-2 pr-3">Platform</th>
                  <th className="py-2 pr-3">Status</th>
                  <th className="py-2 pr-3">Delivery Mode</th>
                  <th className="py-2 pr-3">External ID</th>
                  <th className="py-2 pr-3">Details</th>
                  <th className="py-2">Timestamp</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {publishingLogs.map((pl) => (
                  <tr key={pl.id}>
                    <td className="py-2 pr-3 font-mono text-slate-500">#{pl.item_id || "-"}</td>
                    <td className="py-2 pr-3 capitalize font-medium text-slate-800">{pl.platform}</td>
                    <td className="py-2 pr-3">
                      <span
                        className={`rounded px-2 py-0.5 text-[11px] font-semibold ${
                          pl.status === "published"
                            ? "bg-emerald-50 text-emerald-700"
                            : pl.status === "failed"
                            ? "bg-rose-50 text-rose-700"
                            : "bg-amber-50 text-amber-800"
                        }`}
                      >
                        {pl.status}
                      </span>
                    </td>
                    <td className="py-2 pr-3">
                      <span className="rounded bg-slate-100 px-2 py-0.5 text-[11px] text-slate-700">
                        {pl.delivery_mode}
                      </span>
                    </td>
                    <td className="py-2 pr-3 font-mono text-[11px] text-slate-600">{pl.external_post_id || "-"}</td>
                    <td className="py-2 pr-3 text-slate-600 max-w-xs truncate">{pl.error_message || pl.response_summary}</td>
                    <td className="py-2 text-slate-400">{pl.created_at}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* Notification Center & Multi-Agent Architecture */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <section className="lg:col-span-6 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm space-y-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Bell className="h-4 w-4 text-indigo-600" />
              <h2 className="text-base font-semibold text-slate-900">Notification & Error Center</h2>
            </div>
            <button
              type="button"
              onClick={handleMarkAllRead}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              <CheckCheck className="h-3.5 w-3.5" /> Mark all read
            </button>
          </div>

          {notifications.length === 0 ? (
            <p className="text-xs text-slate-500">No notifications yet.</p>
          ) : (
            <div className="space-y-2 max-h-80 overflow-y-auto pr-1">
              {notifications.map((n) => (
                <div
                  key={n.id}
                  className={`rounded-xl border p-3 text-xs space-y-1 ${
                    n.is_read ? "border-slate-100 bg-slate-50/50" : "border-indigo-200 bg-indigo-50/40"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-slate-900">{n.title}</span>
                    <span className="text-[10px] uppercase tracking-wider text-slate-400">{n.channel}</span>
                  </div>
                  <p className="text-slate-600 whitespace-pre-line line-clamp-3">{n.message}</p>
                </div>
              ))}
            </div>
          )}
        </section>

        <section className="lg:col-span-6 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm space-y-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Bot className="h-4 w-4 text-indigo-600" />
              <h2 className="text-base font-semibold text-slate-900">11-Agent Architecture & Execution Logs</h2>
            </div>
            <span className="text-xs text-slate-400">{agentExecutionLogs.length} runs</span>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5">
            {MULTI_AGENTS.map((ag) => (
              <div key={ag.name} className="rounded-lg border border-slate-100 bg-slate-50/70 px-2.5 py-1.5 text-[11px]">
                <div className="font-semibold text-slate-800">{ag.name}</div>
                <div className="text-slate-500 truncate">{ag.role}</div>
              </div>
            ))}
          </div>

          {agentExecutionLogs.length > 0 && (
            <div className="space-y-1.5 max-h-48 overflow-y-auto pt-2 border-t border-slate-100">
              {agentExecutionLogs.slice(0, 15).map((log) => (
                <div key={log.id} className="flex items-center justify-between gap-2 text-[11px] py-1">
                  <div className="truncate">
                    <Activity className="inline h-3 w-3 text-indigo-500 mr-1" />
                    <strong className="text-slate-800">{log.agent_name}</strong>: <span className="text-slate-600">{log.summary}</span>
                  </div>
                  <span className="text-slate-400 shrink-0">{log.duration_ms}ms</span>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
