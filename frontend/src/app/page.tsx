"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  BarChart3,
  Bell,
  CalendarDays,
  CheckCircle2,
  Clock,
  Inbox,
  LayoutDashboard,
  Link2,
  Menu,
  Pause,
  Play,
  PlayCircle,
  RefreshCw,
  Settings2,
  Sparkles,
  Wand2,
  X,
  Zap,
} from "lucide-react";
import { DashboardResponse, HealthResponse, creovaApi } from "@/lib/api";
import { OnboardingSettingsPanel } from "@/components/OnboardingSettingsPanel";
import { ApprovalInboxPanel } from "@/components/ApprovalInboxPanel";
import { ConnectedAccountsPanel } from "@/components/ConnectedAccountsPanel";
import { AnalyticsAndLogsPanel } from "@/components/AnalyticsAndLogsPanel";
import { SchedulerModes } from "@/components/SchedulerModes";
import { ContentCalendarPanel } from "@/components/ContentCalendarPanel";
import { AgentsAndMonitorPanel } from "@/components/AgentsAndMonitorPanel";

type NavView = "overview" | "approvals" | "setup" | "calendar" | "accounts" | "analytics";

const WORKFLOW_STEPS = [
  "User Profile",
  "Niche Understanding",
  "Trend Research",
  "Content Planning",
  "Platform Generation",
  "Quality Validation",
  "Approval Gate",
  "Publishing Queue",
  "Scheduler",
  "Platform API",
  "Analytics",
  "Optimization",
];

export default function CreovaHomePage() {
  const [activeView, setActiveView] = useState<NavView>("overview");
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [dashboard, setDashboard] = useState<DashboardResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [toast, setToast] = useState<{ msg: string; tone: "success" | "error" } | null>(null);
  const [ticking, setTicking] = useState(false);
  const [runningAi, setRunningAi] = useState(false);

  const showToast = useCallback((msg: string, tone: "success" | "error" = "success") => {
    setToast({ msg, tone });
    setTimeout(() => setToast(null), 4800);
  }, []);

  const refresh = useCallback(async () => {
    try {
      const [h, d] = await Promise.all([creovaApi.health(), creovaApi.dashboard()]);
      setHealth(h);
      setDashboard(d);
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Backend API unreachable on port 8000", "error");
    } finally {
      setLoading(false);
    }
  }, [showToast]);

  useEffect(() => {
    refresh();
    const timer = setInterval(refresh, 15000);
    return () => clearInterval(timer);
  }, [refresh]);

  const handleManualTick = async () => {
    setTicking(true);
    try {
      const res = await creovaApi.runMonitorTick();
      showToast(`Monitor tick checked: ${res.due_count} due item(s), ${res.retry_count} retry item(s).`, "success");
      await refresh();
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Monitor tick failed", "error");
    } finally {
      setTicking(false);
    }
  };

  const handleRunDailyWorkflow = async () => {
    setRunningAi(true);
    try {
      const res = await creovaApi.runWorkflow(true);
      if (res.skipped) {
        showToast(res.reason || "Workflow skipped", "error");
      } else {
        const count = res.items?.length || 0;
        showToast(`Multi-agent pipeline generated ${count} platform-specific post(s)!`, "success");
        if (dashboard?.automation_settings?.automation_mode === "approval_required") {
          setActiveView("approvals");
        }
      }
      await refresh();
    } catch (err) {
      showToast(
        err instanceof Error ? err.message : "Complete Initial Automation Setup before running the AI workflow.",
        "error"
      );
      setActiveView("setup");
    } finally {
      setRunningAi(false);
    }
  };

  const handleTogglePause = async () => {
    const current = dashboard?.automation_settings?.automation_status || "active";
    const next = current === "active" ? "paused" : "active";
    try {
      await creovaApi.setAutomationStatus(next);
      showToast(`Automation ${next === "active" ? "resumed" : "paused"}.`, "success");
      await refresh();
    } catch (err) {
      showToast(err instanceof Error ? err.message : "Configure automation setup first", "error");
    }
  };

  const analytics = dashboard?.analytics || {
    total_items: 0,
    active_schedules: 0,
    pending_approval: 0,
    published_count: 0,
    scheduled_count: 0,
    failed_count: 0,
    paused_count: 0,
    success_rate_pct: 100,
    by_platform: {},
    by_status: {},
    recommendations: [],
  };

  const prefs = dashboard?.preferences;
  const settings = dashboard?.automation_settings;
  const unreadCount = dashboard?.unread_notifications || 0;

  const navItems: Array<{ id: NavView; label: string; icon: React.ElementType; badge?: number }> = [
    { id: "overview", label: "Overview", icon: LayoutDashboard },
    { id: "approvals", label: "Approval Inbox", icon: Inbox, badge: analytics.pending_approval || undefined },
    { id: "setup", label: "Automation Setup", icon: Settings2 },
    { id: "calendar", label: "Calendar & Studio", icon: CalendarDays },
    { id: "accounts", label: "Social Accounts", icon: Link2 },
    { id: "analytics", label: "Analytics & Alerts", icon: BarChart3, badge: unreadCount || undefined },
  ];

  return (
    <div className="min-h-screen bg-slate-50 flex flex-col">
      {/* Top Navbar */}
      <header className="border-b border-slate-200 bg-white/95 backdrop-blur sticky top-0 z-30">
        <div className="mx-auto max-w-7xl px-4 sm:px-6 py-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileMenuOpen((v) => !v)}
              className="lg:hidden rounded-lg border border-slate-200 p-1.5 text-slate-700"
              aria-label="Toggle navigation"
            >
              {mobileMenuOpen ? <X className="h-4 w-4" /> : <Menu className="h-4 w-4" />}
            </button>
            <div className="h-9 w-9 rounded-xl bg-indigo-600 text-white flex items-center justify-center font-bold shadow-sm">
              <Zap className="h-5 w-5" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h1 className="text-base sm:text-lg font-bold tracking-tight text-slate-900">CREOVA</h1>
                <span className="hidden sm:inline-block rounded-full bg-indigo-50 border border-indigo-200 px-2 py-0.5 text-[10px] font-semibold text-indigo-700">
                  Autonomous AI Social Media Manager
                </span>
              </div>
              <p className="text-[11px] text-slate-500">Create Once. Grow Everywhere. Automate Your Digital Presence.</p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {health && (
              <span className="hidden md:inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs text-slate-700">
                <Clock className="h-3.5 w-3.5 text-indigo-600" />
                {settings?.timezone || health.timezone} · {health.now_ist}
              </span>
            )}

            <button
              type="button"
              onClick={handleRunDailyWorkflow}
              disabled={runningAi}
              className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white px-3 py-1.5 text-xs font-semibold transition shadow-sm"
            >
              <Wand2 className="h-3.5 w-3.5" />
              {runningAi ? "Generating..." : "Run Daily AI Workflow"}
            </button>

            <button
              type="button"
              onClick={handleManualTick}
              disabled={ticking}
              className="inline-flex items-center gap-1.5 rounded-xl bg-slate-900 hover:bg-slate-800 text-white px-3 py-1.5 text-xs font-semibold transition"
            >
              <PlayCircle className="h-3.5 w-3.5" />
              {ticking ? "Checking..." : "Run Tick"}
            </button>

            <button
              type="button"
              onClick={() => setActiveView("analytics")}
              className="relative inline-flex items-center justify-center rounded-xl border border-slate-200 bg-white hover:bg-slate-50 p-1.5 text-slate-700"
              title="Notifications"
            >
              <Bell className="h-4 w-4" />
              {unreadCount > 0 && (
                <span className="absolute -top-1 -right-1 h-4 min-w-[16px] px-1 rounded-full bg-rose-600 text-[10px] font-bold text-white flex items-center justify-center">
                  {unreadCount}
                </span>
              )}
            </button>

            <button
              type="button"
              onClick={refresh}
              className="inline-flex items-center gap-1 rounded-xl border border-slate-200 bg-white hover:bg-slate-50 p-1.5 text-slate-700"
              title="Refresh dashboard"
            >
              <RefreshCw className="h-4 w-4" />
            </button>
          </div>
        </div>
      </header>

      {toast && (
        <div className="fixed bottom-5 right-5 z-50">
          <div
            className={`rounded-xl border px-4 py-3 text-xs font-semibold shadow-lg flex items-center gap-2 ${
              toast.tone === "success"
                ? "bg-emerald-900 text-white border-emerald-700"
                : "bg-rose-900 text-white border-rose-700"
            }`}
          >
            <CheckCircle2 className="h-4 w-4 shrink-0" />
            <span>{toast.msg}</span>
          </div>
        </div>
      )}

      {health && health.api_version !== "2026-12-12-v3" && (
        <div className="mx-auto max-w-7xl w-full px-4 sm:px-6 pt-4">
          <div className="rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 text-xs text-amber-950 flex items-start gap-2.5 shadow-sm">
            <AlertTriangle className="h-4 w-4 text-amber-600 shrink-0 mt-0.5" />
            <div>
              <p className="font-bold">Backend restart required for MP4 video generation &amp; watermarks</p>
              <p className="mt-0.5 text-amber-800">
                Your frontend is up to date, but the Python API running on port 8000 is an older process. Stop{" "}
                <code className="rounded bg-amber-100 px-1 py-0.5 font-mono">creova_server.py</code> (Ctrl+C in its terminal) and run{" "}
                <code className="rounded bg-amber-100 px-1 py-0.5 font-mono">python creova_server.py</code> again.
              </p>
            </div>
          </div>
        </div>
      )}

      {health && health.api_version === "2026-12-12-v3" && health.video_engine === false && (
        <div className="mx-auto max-w-7xl w-full px-4 sm:px-6 pt-4">
          <div className="rounded-xl border border-rose-300 bg-rose-50 px-4 py-3 text-xs text-rose-950 flex items-start gap-2.5 shadow-sm">
            <AlertTriangle className="h-4 w-4 text-rose-600 shrink-0 mt-0.5" />
            <div>
              <p className="font-bold">FFmpeg video encoder not detected by backend</p>
              <p className="mt-0.5 text-rose-800">
                MP4 video rendering needs FFmpeg available in the backend environment. Restart the terminal after installing FFmpeg or install{" "}
                <code className="rounded bg-rose-100 px-1 py-0.5 font-mono">imageio-ffmpeg</code>.
              </p>
            </div>
          </div>
        </div>
      )}

      <div className="mx-auto max-w-7xl w-full px-4 sm:px-6 py-6 grid grid-cols-1 lg:grid-cols-12 gap-6 flex-1">
        {/* Responsive Sidebar */}
        <aside className={`lg:col-span-3 xl:col-span-2 space-y-4 ${mobileMenuOpen ? "block" : "hidden lg:block"}`}>
          <nav className="rounded-2xl border border-slate-200 bg-white p-2.5 shadow-sm space-y-1">
            {navItems.map((item) => {
              const Icon = item.icon;
              const active = activeView === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => {
                    setActiveView(item.id);
                    setMobileMenuOpen(false);
                  }}
                  className={`w-full flex items-center justify-between gap-2 rounded-xl px-3 py-2 text-xs font-semibold transition ${
                    active ? "bg-indigo-600 text-white shadow-sm" : "text-slate-700 hover:bg-slate-100"
                  }`}
                >
                  <span className="flex items-center gap-2">
                    <Icon className="h-4 w-4 shrink-0" />
                    {item.label}
                  </span>
                  {item.badge !== undefined && item.badge > 0 && (
                    <span
                      className={`rounded-full px-1.5 py-0.5 text-[10px] font-bold ${
                        active ? "bg-white/20 text-white" : "bg-amber-100 text-amber-800"
                      }`}
                    >
                      {item.badge}
                    </span>
                  )}
                </button>
              );
            })}
          </nav>

          {/* Strategy Snapshot Card */}
          <div className="rounded-2xl border border-slate-200 bg-white p-3.5 shadow-sm space-y-2.5 text-xs">
            <div className="font-semibold text-slate-900 flex items-center justify-between">
              <span>Automation Pulse</span>
              <span
                className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${
                  settings?.automation_status === "active"
                    ? "bg-emerald-50 text-emerald-700"
                    : "bg-amber-50 text-amber-800"
                }`}
              >
                {settings?.automation_status || "setup"}
              </span>
            </div>
            <div className="text-[11px] text-slate-600 space-y-1">
              <div>
                <strong>Niche:</strong> {prefs?.niche || "Not configured"}
              </div>
              <div>
                <strong>Mode:</strong>{" "}
                {settings?.automation_mode === "fully_automatic" ? "Mode B · Fully Automatic" : "Mode A · Approval Required"}
              </div>
              {settings?.automation_mode === "approval_required" && (
                <div>
                  <strong>Approval Time:</strong> {settings.approval_time_local} ({settings.timezone})
                </div>
              )}
            </div>
            {settings && (
              <button
                type="button"
                onClick={handleTogglePause}
                className="w-full inline-flex items-center justify-center gap-1.5 rounded-xl border border-slate-200 bg-slate-50 hover:bg-slate-100 py-1.5 text-[11px] font-semibold text-slate-700"
              >
                {settings.automation_status === "active" ? <Pause className="h-3 w-3" /> : <Play className="h-3 w-3" />}
                {settings.automation_status === "active" ? "Pause Automation" : "Resume Automation"}
              </button>
            )}
          </div>
        </aside>

        {/* Main Content */}
        <main className="lg:col-span-9 xl:col-span-10 space-y-6">
          {/* KPI Strip */}
          <section className="grid grid-cols-2 sm:grid-cols-4 gap-3.5">
            <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
              <div className="text-xs text-slate-500">Scheduled / Queued</div>
              <div className="text-2xl font-bold text-slate-900 mt-1">{analytics.scheduled_count}</div>
              <div className="text-[11px] text-slate-400 mt-0.5">{analytics.active_schedules} active schedule(s)</div>
            </div>
            <button
              type="button"
              onClick={() => setActiveView("approvals")}
              className="text-left rounded-2xl border border-amber-200 bg-amber-50/50 hover:bg-amber-50 p-4 shadow-sm transition"
            >
              <div className="flex items-center gap-1 text-xs text-amber-800 font-medium">
                <Sparkles className="h-3.5 w-3.5" /> Pending Approval
              </div>
              <div className="text-2xl font-bold text-amber-900 mt-1">{analytics.pending_approval}</div>
              <div className="text-[11px] text-amber-700/80 mt-0.5">Open Approval Inbox →</div>
            </button>
            <div className="rounded-2xl border border-emerald-200 bg-emerald-50/40 p-4 shadow-sm">
              <div className="text-xs text-emerald-800 font-medium">Published</div>
              <div className="text-2xl font-bold text-emerald-900 mt-1">{analytics.published_count}</div>
              <div className="text-[11px] text-emerald-700/80 mt-0.5">{analytics.success_rate_pct}% delivery rate</div>
            </div>
            <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
              <div className="text-xs text-slate-500">Failed / Skipped</div>
              <div className="text-2xl font-bold text-slate-900 mt-1">
                {analytics.failed_count} / {analytics.skipped_count || 0}
              </div>
              <div className="text-[11px] text-slate-400 mt-0.5">Idempotent retry guarded</div>
            </div>
          </section>

          {loading && !dashboard ? (
            <div className="rounded-2xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
              Connecting to CREOVA backend...
            </div>
          ) : (
            <>
              {activeView === "overview" && (
                <div className="space-y-6">
                  {!prefs?.onboarding_completed && (
                    <div className="rounded-2xl border border-indigo-200 bg-indigo-50/70 p-5 flex flex-wrap items-center justify-between gap-4">
                      <div>
                        <h2 className="text-sm font-bold text-indigo-950">Welcome to CREOVA — Set Your Niche Once</h2>
                        <p className="text-xs text-indigo-800 mt-0.5">
                          Complete the 12-point Initial Automation Setup to unlock autonomous daily planning, custom approval times, and platform-specific publishing.
                        </p>
                      </div>
                      <button
                        type="button"
                        onClick={() => setActiveView("setup")}
                        className="rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white px-4 py-2 text-xs font-semibold shadow-sm"
                      >
                        Start Automation Setup
                      </button>
                    </div>
                  )}

                  {/* Daily Autonomous Pipeline Map */}
                  <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm space-y-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <h2 className="text-sm font-semibold text-slate-900">Autonomous Daily Content Workflow</h2>
                      <span className="text-xs text-slate-500">
                        IG: {settings?.ig_publish_time_local || "09:00"} · LI: {settings?.li_publish_time_local || "11:00"} ({settings?.timezone || "Asia/Kolkata"})
                      </span>
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {WORKFLOW_STEPS.map((step, i) => (
                        <span
                          key={step}
                          className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1 text-[11px] font-medium text-slate-700"
                        >
                          <span className="text-[10px] font-bold text-indigo-600">{i + 1}.</span>
                          {step}
                        </span>
                      ))}
                    </div>
                  </section>

                  <SchedulerModes onUpdated={refresh} onToast={showToast} />
                  <AgentsAndMonitorPanel analytics={analytics} logs={dashboard?.logs || []} />
                </div>
              )}

              {activeView === "approvals" && (
                <ApprovalInboxPanel
                  items={dashboard?.items || []}
                  approvals={dashboard?.approvals || []}
                  onUpdated={refresh}
                  onToast={showToast}
                />
              )}

              {activeView === "setup" && (
                <OnboardingSettingsPanel
                  preferences={prefs}
                  settings={settings}
                  onUpdated={refresh}
                  onToast={showToast}
                />
              )}

              {activeView === "calendar" && (
                <div className="space-y-6">
                  {dashboard?.calendar_entries && dashboard.calendar_entries.length > 0 && (
                    <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm space-y-3">
                      <h2 className="text-base font-semibold text-slate-900">AI Content Planning Calendar</h2>
                      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                        {dashboard.calendar_entries.slice(0, 6).map((ce) => (
                          <div key={ce.id} className="rounded-xl border border-slate-200 bg-slate-50/70 p-3 text-xs space-y-1">
                            <div className="flex items-center justify-between">
                              <span className="font-semibold text-indigo-700 capitalize">{ce.platform} · {ce.content_format}</span>
                              <span className="text-slate-400">{ce.plan_date_local}</span>
                            </div>
                            <div className="font-semibold text-slate-900">{ce.topic}</div>
                            <div className="text-slate-500">{ce.pillar}</div>
                          </div>
                        ))}
                      </div>
                    </section>
                  )}
                  <ContentCalendarPanel
                    items={dashboard?.items || []}
                    weeklyPlan={dashboard?.weekly_plan || {}}
                    onUpdated={refresh}
                    onToast={showToast}
                  />
                </div>
              )}

              {activeView === "accounts" && (
                <ConnectedAccountsPanel
                  user={dashboard?.user}
                  accounts={dashboard?.accounts || []}
                  connectors={dashboard?.connectors}
                  onUpdated={refresh}
                  onToast={showToast}
                />
              )}

              {activeView === "analytics" && (
                <AnalyticsAndLogsPanel
                  analytics={analytics}
                  preferences={prefs}
                  publishingLogs={dashboard?.publishing_logs || []}
                  agentExecutionLogs={dashboard?.agent_execution_logs || []}
                  notifications={dashboard?.notifications || []}
                  onUpdated={refresh}
                  onToast={showToast}
                />
              )}
            </>
          )}
        </main>
      </div>
    </div>
  );
}
