"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import { AlertTriangle, CheckCircle2, Clock, Pause, Play, Save, ShieldAlert, Sparkles, Square } from "lucide-react";
import { AutomationSettings, UserPreferences, creovaApi } from "@/lib/api";

interface OnboardingSettingsPanelProps {
  preferences: UserPreferences | null | undefined;
  settings: AutomationSettings | null | undefined;
  onUpdated: () => Promise<void>;
  onToast: (msg: string, tone?: "success" | "error") => void;
}

const TIMEZONES = [
  "Asia/Kolkata",
  "America/New_York",
  "America/Chicago",
  "America/Denver",
  "America/Los_Angeles",
  "Europe/London",
  "Europe/Berlin",
  "Europe/Paris",
  "Asia/Dubai",
  "Asia/Singapore",
  "Asia/Tokyo",
  "Australia/Sydney",
  "UTC",
];

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const FORMAT_OPTIONS = [
  { id: "text", label: "Text Posts" },
  { id: "image", label: "Images" },
  { id: "carousel", label: "Carousels" },
  { id: "reel", label: "Reels / Videos" },
];

function toMinutes(hhmm: string): number {
  const [h, m] = (hhmm || "00:00").split(":").map(Number);
  return (h || 0) * 60 + (m || 0);
}

export function OnboardingSettingsPanel({
  preferences,
  settings,
  onUpdated,
  onToast,
}: OnboardingSettingsPanelProps) {
  const [niche, setNiche] = useState(preferences?.niche || "Generative AI & Creator Systems");
  const [accountDescription, setAccountDescription] = useState(
    preferences?.account_description ||
      "Sharing practical AI workflows, builder lessons, and productivity systems for modern creators."
  );
  const [targetAudience, setTargetAudience] = useState(
    preferences?.target_audience || "Students, indie creators, founders, and engineers"
  );
  const [platforms, setPlatforms] = useState<string[]>(preferences?.platforms || ["instagram", "linkedin"]);
  const [contentLanguage, setContentLanguage] = useState(preferences?.content_language || "English");
  const [styleTone, setStyleTone] = useState(
    preferences?.style_tone || "Clear, practical, storytelling-driven, and zero-fluff"
  );
  const [contentFormats, setContentFormats] = useState<string[]>(
    preferences?.content_formats || ["text", "image", "carousel", "reel"]
  );
  const [frequency, setFrequency] = useState<"daily" | "weekly" | "custom">(settings?.frequency || "daily");
  const [daysOfWeek, setDaysOfWeek] = useState<string[]>(settings?.days_of_week || ["Mon", "Wed", "Fri"]);
  const [customDatesText, setCustomDatesText] = useState((settings?.custom_dates || []).join(", "));
  const [timezone, setTimezone] = useState(settings?.timezone || "Asia/Kolkata");
  const [automationMode, setAutomationMode] = useState<"approval_required" | "fully_automatic">(
    settings?.automation_mode || "approval_required"
  );
  const [autoAuthorized, setAutoAuthorized] = useState(Boolean(settings?.auto_publish_authorized));
  const [approvalTime, setApprovalTime] = useState(settings?.approval_time_local || "06:30");
  const [separateApproval, setSeparateApproval] = useState(Boolean(settings?.separate_approval_times));
  const [igApprovalTime, setIgApprovalTime] = useState(settings?.ig_approval_time_local || "06:30");
  const [liApprovalTime, setLiApprovalTime] = useState(settings?.li_approval_time_local || "07:00");
  const [igPublishTime, setIgPublishTime] = useState(settings?.ig_publish_time_local || "09:00");
  const [liPublishTime, setLiPublishTime] = useState(settings?.li_publish_time_local || "11:00");
  const [minReviewWindow, setMinReviewWindow] = useState(settings?.min_review_window_minutes ?? 30);
  const [fallbackRule, setFallbackRule] = useState<"skip" | "reschedule">(settings?.fallback_rule || "skip");
  const [notifChannels, setNotifChannels] = useState<string[]>(settings?.notification_channels || ["in_app"]);
  const [notifEmail, setNotifEmail] = useState(settings?.notification_email || "");
  const [telegramChatId, setTelegramChatId] = useState(settings?.telegram_chat_id || "");
  const [saving, setSaving] = useState(false);
  const isDirtyRef = useRef(false);
  const hasHydratedRef = useRef(false);

  useEffect(() => {
    if (isDirtyRef.current) return;
    if (hasHydratedRef.current && !preferences && !settings) return;
    if (preferences) {
      setNiche(preferences.niche || "");
      setAccountDescription(preferences.account_description || "");
      setTargetAudience(preferences.target_audience || "");
      if (preferences.platforms?.length) setPlatforms(preferences.platforms);
      setContentLanguage(preferences.content_language || "English");
      setStyleTone(preferences.style_tone || "");
      if (preferences.content_formats?.length) setContentFormats(preferences.content_formats);
    }
    if (settings) {
      setFrequency(settings.frequency);
      setDaysOfWeek(settings.days_of_week || []);
      setCustomDatesText((settings.custom_dates || []).join(", "));
      setTimezone(settings.timezone || "Asia/Kolkata");
      setAutomationMode(settings.automation_mode);
      setAutoAuthorized(Boolean(settings.auto_publish_authorized));
      setApprovalTime(settings.approval_time_local || "06:30");
      setSeparateApproval(Boolean(settings.separate_approval_times));
      setIgApprovalTime(settings.ig_approval_time_local || "06:30");
      setLiApprovalTime(settings.li_approval_time_local || "07:00");
      setIgPublishTime(settings.ig_publish_time_local || "09:00");
      setLiPublishTime(settings.li_publish_time_local || "11:00");
      setMinReviewWindow(settings.min_review_window_minutes ?? 30);
      setFallbackRule(settings.fallback_rule || "skip");
      setNotifChannels(settings.notification_channels || ["in_app"]);
      setNotifEmail(settings.notification_email || "");
      setTelegramChatId(settings.telegram_chat_id || "");
    }
    if (preferences || settings) {
      hasHydratedRef.current = true;
    }
  }, [preferences, settings]);

  const scheduleWarnings = useMemo(() => {
    if (automationMode !== "approval_required") return [];
    const warns: string[] = [];
    const checks: Array<{ plat: string; app: string; pub: string }> = [];
    if (platforms.includes("instagram")) {
      checks.push({ plat: "Instagram", app: separateApproval ? igApprovalTime : approvalTime, pub: igPublishTime });
    }
    if (platforms.includes("linkedin")) {
      checks.push({ plat: "LinkedIn", app: separateApproval ? liApprovalTime : approvalTime, pub: liPublishTime });
    }
    for (const c of checks) {
      const diff = toMinutes(c.pub) - toMinutes(c.app);
      if (diff <= 0) {
        warns.push(
          `${c.plat}: Approval time (${c.app}) is later than or equal to publishing time (${c.pub}). Adjust your approval time earlier.`
        );
      } else if (diff < minReviewWindow) {
        warns.push(
          `${c.plat}: Review window is ${diff} min, which is below your ${minReviewWindow}-min minimum review window.`
        );
      }
    }
    return warns;
  }, [
    automationMode,
    platforms,
    separateApproval,
    approvalTime,
    igApprovalTime,
    liApprovalTime,
    igPublishTime,
    liPublishTime,
    minReviewWindow,
  ]);

  const toggleItem = (list: string[], setList: (v: string[]) => void, value: string, minOne = true) => {
    isDirtyRef.current = true;
    if (list.includes(value)) {
      if (!minOne || list.length > 1) setList(list.filter((x) => x !== value));
    } else {
      setList([...list, value]);
    }
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (automationMode === "fully_automatic" && !autoAuthorized) {
      onToast("Please check the explicit authorization box to enable Fully Automatic publishing.", "error");
      return;
    }
    setSaving(true);
    try {
      const customDates = customDatesText
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
      const res = await creovaApi.saveOnboarding({
        niche,
        account_description: accountDescription,
        target_audience: targetAudience,
        platforms,
        content_language: contentLanguage,
        style_tone: styleTone,
        content_formats: contentFormats,
        frequency,
        days_of_week: daysOfWeek,
        custom_dates: customDates,
        timezone,
        automation_mode: automationMode,
        auto_publish_authorized: autoAuthorized,
        approval_time_local: approvalTime,
        separate_approval_times: separateApproval,
        ig_approval_time_local: igApprovalTime,
        li_approval_time_local: liApprovalTime,
        ig_publish_time_local: igPublishTime,
        li_publish_time_local: liPublishTime,
        min_review_window_minutes: minReviewWindow,
        fallback_rule: fallbackRule,
        notification_channels: notifChannels,
        notification_email: notifEmail,
        telegram_chat_id: telegramChatId,
        automation_status: settings?.automation_status || "active",
      });
      if (res.validation?.warnings?.length) {
        onToast(`Strategy saved with warning: ${res.validation.warnings[0]}`, "error");
      } else {
        onToast("CREOVA niche strategy and automation schedule saved!", "success");
      }
      isDirtyRef.current = false;
      await onUpdated();
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Failed to save settings", "error");
    } finally {
      setSaving(false);
    }
  };

  const handleStatusChange = async (status: "active" | "paused" | "stopped") => {
    try {
      await creovaApi.setAutomationStatus(status);
      onToast(`Automation set to ${status}.`, "success");
      await onUpdated();
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Status update failed", "error");
    }
  };

  return (
    <div className="space-y-6">
      <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm flex flex-wrap items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2">
            <Sparkles className="h-4 w-4 text-indigo-600" />
            <h2 className="text-base font-semibold text-slate-900">
              {preferences?.onboarding_completed ? "Automation Strategy & Settings" : "Initial Automation Setup"}
            </h2>
          </div>
          <p className="text-xs text-slate-500 mt-0.5">
            Set your niche once — CREOVA plans, generates, validates, and schedules platform-native content daily.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <span
            className={`rounded-full px-3 py-1 text-xs font-semibold border ${
              settings?.automation_status === "active"
                ? "bg-emerald-50 text-emerald-700 border-emerald-200"
                : settings?.automation_status === "paused"
                ? "bg-amber-50 text-amber-800 border-amber-200"
                : "bg-slate-100 text-slate-600 border-slate-200"
            }`}
          >
            Status: {(settings?.automation_status || "not saved").toUpperCase()}
          </span>
          {settings && (
            <>
              <button
                type="button"
                onClick={() => handleStatusChange(settings.automation_status === "active" ? "paused" : "active")}
                className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white hover:bg-slate-50 px-3 py-1.5 text-xs font-semibold text-slate-700"
              >
                {settings.automation_status === "active" ? <Pause className="h-3.5 w-3.5" /> : <Play className="h-3.5 w-3.5" />}
                {settings.automation_status === "active" ? "Pause Automation" : "Resume Automation"}
              </button>
              <button
                type="button"
                onClick={() => handleStatusChange("stopped")}
                className="inline-flex items-center gap-1.5 rounded-xl border border-rose-200 bg-rose-50 hover:bg-rose-100 px-3 py-1.5 text-xs font-semibold text-rose-700"
              >
                <Square className="h-3.5 w-3.5" /> Stop
              </button>
            </>
          )}
        </div>
      </section>

      <form
        onSubmit={handleSave}
        onChangeCapture={() => {
          isDirtyRef.current = true;
        }}
        className="space-y-6"
      >
        {/* Section 1: Niche & Audience */}
        <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm space-y-4">
          <h3 className="text-sm font-semibold text-slate-900">1. Niche, Audience & Content Identity</h3>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Content Niche / Primary Topic</label>
              <input
                type="text"
                required
                value={niche}
                onChange={(e) => setNiche(e.target.value)}
                placeholder="e.g. Generative AI Engineering, Personal Finance, Daily Tech Vlog"
                className="w-full rounded-xl border border-slate-200 px-3.5 py-2 text-sm focus:border-indigo-500 focus:outline-none"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Target Audience</label>
              <input
                type="text"
                required
                value={targetAudience}
                onChange={(e) => setTargetAudience(e.target.value)}
                placeholder="e.g. Software engineers, college students, startup founders"
                className="w-full rounded-xl border border-slate-200 px-3.5 py-2 text-sm focus:border-indigo-500 focus:outline-none"
              />
            </div>
            <div className="md:col-span-2">
              <label className="block text-xs font-medium text-slate-700 mb-1">Account Description & Interests</label>
              <textarea
                rows={2}
                value={accountDescription}
                onChange={(e) => setAccountDescription(e.target.value)}
                placeholder="Describe what your account stands for and topics to focus on or avoid..."
                className="w-full rounded-xl border border-slate-200 px-3.5 py-2 text-sm focus:border-indigo-500 focus:outline-none"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Preferred Content Language</label>
              <input
                type="text"
                value={contentLanguage}
                onChange={(e) => setContentLanguage(e.target.value)}
                className="w-full rounded-xl border border-slate-200 px-3.5 py-2 text-sm focus:border-indigo-500 focus:outline-none"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Content Style & Tone</label>
              <input
                type="text"
                value={styleTone}
                onChange={(e) => setStyleTone(e.target.value)}
                className="w-full rounded-xl border border-slate-200 px-3.5 py-2 text-sm focus:border-indigo-500 focus:outline-none"
              />
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4 pt-2">
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-2">Social Media Platforms</label>
              <div className="flex flex-wrap gap-2">
                {(["instagram", "linkedin"] as const).map((plat) => (
                  <button
                    key={plat}
                    type="button"
                    onClick={() => toggleItem(platforms, setPlatforms, plat, true)}
                    className={`px-4 py-2 rounded-xl text-xs font-semibold border transition ${
                      platforms.includes(plat)
                        ? "bg-slate-900 text-white border-slate-900"
                        : "bg-white text-slate-600 border-slate-200 hover:bg-slate-50"
                    }`}
                  >
                    {plat === "instagram" ? "Instagram" : "LinkedIn"}
                  </button>
                ))}
              </div>
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-2">Content Formats</label>
              <div className="flex flex-wrap gap-2">
                {FORMAT_OPTIONS.map((fmt) => (
                  <button
                    key={fmt.id}
                    type="button"
                    onClick={() => toggleItem(contentFormats, setContentFormats, fmt.id, true)}
                    className={`px-3 py-1.5 rounded-xl text-xs font-medium border transition ${
                      contentFormats.includes(fmt.id)
                        ? "bg-indigo-50 text-indigo-700 border-indigo-300"
                        : "bg-white text-slate-600 border-slate-200 hover:bg-slate-50"
                    }`}
                  >
                    {fmt.label}
                  </button>
                ))}
              </div>
            </div>
          </div>
        </section>

        {/* Section 2: Mode A vs Mode B + Custom Approval Time & Publishing Times */}
        <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm space-y-5">
          <h3 className="text-sm font-semibold text-slate-900">2. Automation Mode, Custom Approval Time & Schedule</h3>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <button
              type="button"
              onClick={() => {
                isDirtyRef.current = true;
                setAutomationMode("approval_required");
              }}
              className={`rounded-2xl border p-4 text-left transition ${
                automationMode === "approval_required"
                  ? "border-indigo-600 bg-indigo-50/50 ring-1 ring-indigo-600"
                  : "border-slate-200 bg-white hover:bg-slate-50"
              }`}
            >
              <div className="text-sm font-semibold text-slate-900">MODE A: Approval Required</div>
              <p className="text-xs text-slate-600 mt-1">
                AI plans & generates content, then notifies you at your custom approval time. Nothing publishes unless you approve.
              </p>
            </button>
            <button
              type="button"
              onClick={() => {
                isDirtyRef.current = true;
                setAutomationMode("fully_automatic");
              }}
              className={`rounded-2xl border p-4 text-left transition ${
                automationMode === "fully_automatic"
                  ? "border-emerald-600 bg-emerald-50/50 ring-1 ring-emerald-600"
                  : "border-slate-200 bg-white hover:bg-slate-50"
              }`}
            >
              <div className="text-sm font-semibold text-slate-900">MODE B: Fully Automatic</div>
              <p className="text-xs text-slate-600 mt-1">
                Zero daily approval requests. AI researches, validates quality, queues, and publishes automatically at your configured times.
              </p>
            </button>
          </div>

          {automationMode === "fully_automatic" && (
            <label className="flex items-start gap-2.5 rounded-xl border border-emerald-200 bg-emerald-50/70 p-3.5 text-xs text-emerald-900 cursor-pointer">
              <input
                type="checkbox"
                checked={autoAuthorized}
                onChange={(e) => setAutoAuthorized(e.target.checked)}
                className="mt-0.5 rounded border-emerald-400"
              />
              <span>
                <strong>Explicit Authorization:</strong> I authorize CREOVA to automatically generate, quality-check, and publish content to my connected Instagram and LinkedIn accounts at the scheduled times without daily approval prompts.
              </span>
            </label>
          )}

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Timezone (DST-aware)</label>
              <select
                value={timezone}
                onChange={(e) => setTimezone(e.target.value)}
                className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm bg-white focus:border-indigo-500 focus:outline-none"
              >
                {TIMEZONES.map((tz) => (
                  <option key={tz} value={tz}>
                    {tz}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Posting Frequency</label>
              <select
                value={frequency}
                onChange={(e) => setFrequency(e.target.value as "daily" | "weekly" | "custom")}
                className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm bg-white focus:border-indigo-500 focus:outline-none"
              >
                <option value="daily">Daily</option>
                <option value="weekly">Weekly (Selected Days)</option>
                <option value="custom">Custom Dates</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Instagram Publish Time</label>
              <input
                type="time"
                value={igPublishTime}
                onChange={(e) => setIgPublishTime(e.target.value)}
                className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">LinkedIn Publish Time</label>
              <input
                type="time"
                value={liPublishTime}
                onChange={(e) => setLiPublishTime(e.target.value)}
                className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
              />
            </div>
          </div>

          {frequency === "weekly" && (
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1.5">Active Days</label>
              <div className="flex flex-wrap gap-1.5">
                {WEEKDAYS.map((d) => (
                  <button
                    key={d}
                    type="button"
                    onClick={() => toggleItem(daysOfWeek, setDaysOfWeek, d, true)}
                    className={`px-3 py-1 rounded-lg text-xs font-medium border ${
                      daysOfWeek.includes(d)
                        ? "bg-slate-900 text-white border-slate-900"
                        : "bg-white text-slate-600 border-slate-200"
                    }`}
                  >
                    {d}
                  </button>
                ))}
              </div>
            </div>
          )}

          {frequency === "custom" && (
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Custom Dates (comma-separated YYYY-MM-DD)</label>
              <input
                type="text"
                value={customDatesText}
                onChange={(e) => setCustomDatesText(e.target.value)}
                placeholder="2026-12-12, 2026-12-15, 2026-12-20"
                className="w-full rounded-xl border border-slate-200 px-3.5 py-2 text-sm"
              />
            </div>
          )}

          {automationMode === "approval_required" && (
            <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-4 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2 text-xs font-semibold text-slate-800">
                  <Clock className="h-4 w-4 text-indigo-600" />
                  Custom Daily Approval Request Time
                </div>
                <label className="inline-flex items-center gap-2 text-xs text-slate-700 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={separateApproval}
                    onChange={(e) => setSeparateApproval(e.target.checked)}
                    className="rounded border-slate-300"
                  />
                  Separate approval times per platform
                </label>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
                {!separateApproval ? (
                  <div>
                    <label className="block text-xs font-medium text-slate-700 mb-1">Daily Approval Time</label>
                    <input
                      type="time"
                      value={approvalTime}
                      onChange={(e) => setApprovalTime(e.target.value)}
                      className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm"
                    />
                  </div>
                ) : (
                  <>
                    <div>
                      <label className="block text-xs font-medium text-slate-700 mb-1">Instagram Approval Time</label>
                      <input
                        type="time"
                        value={igApprovalTime}
                        onChange={(e) => setIgApprovalTime(e.target.value)}
                        className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-medium text-slate-700 mb-1">LinkedIn Approval Time</label>
                      <input
                        type="time"
                        value={liApprovalTime}
                        onChange={(e) => setLiApprovalTime(e.target.value)}
                        className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm"
                      />
                    </div>
                  </>
                )}

                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">Min Review Window (minutes)</label>
                  <input
                    type="number"
                    min={5}
                    max={720}
                    value={minReviewWindow}
                    onChange={(e) => setMinReviewWindow(Number(e.target.value) || 30)}
                    className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm"
                  />
                </div>

                <div>
                  <label className="block text-xs font-medium text-slate-700 mb-1">If Unapproved Before Deadline</label>
                  <select
                    value={fallbackRule}
                    onChange={(e) => setFallbackRule(e.target.value as "skip" | "reschedule")}
                    className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm"
                  >
                    <option value="skip">Skip today&apos;s post</option>
                    <option value="reschedule">Reschedule to next valid day</option>
                  </select>
                </div>
              </div>

              {scheduleWarnings.length > 0 && (
                <div className="rounded-xl border border-amber-300 bg-amber-50 p-3 space-y-1">
                  {scheduleWarnings.map((w, i) => (
                    <div key={i} className="flex items-start gap-2 text-xs text-amber-900">
                      <AlertTriangle className="h-4 w-4 text-amber-600 shrink-0 mt-0.5" />
                      <span>{w}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </section>

        {/* Section 3: Notification Preferences */}
        <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm space-y-4">
          <h3 className="text-sm font-semibold text-slate-900">3. Notification Preferences</h3>
          <div className="flex flex-wrap gap-2">
            {[
              { id: "in_app", label: "In-App Notification Center" },
              { id: "telegram", label: "Telegram" },
              { id: "email", label: "Email" },
            ].map((ch) => (
              <button
                key={ch.id}
                type="button"
                onClick={() => toggleItem(notifChannels, setNotifChannels, ch.id, true)}
                className={`px-3.5 py-2 rounded-xl text-xs font-semibold border transition ${
                  notifChannels.includes(ch.id)
                    ? "bg-indigo-600 text-white border-indigo-600"
                    : "bg-white text-slate-600 border-slate-200"
                }`}
              >
                {ch.label}
              </button>
            ))}
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Notification Email (optional)</label>
              <input
                type="email"
                value={notifEmail}
                onChange={(e) => setNotifEmail(e.target.value)}
                placeholder="you@domain.com"
                className="w-full rounded-xl border border-slate-200 px-3.5 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">Telegram Chat ID override (optional)</label>
              <input
                type="text"
                value={telegramChatId}
                onChange={(e) => setTelegramChatId(e.target.value)}
                placeholder="Uses .env TELEGRAM_CHAT_ID if blank"
                className="w-full rounded-xl border border-slate-200 px-3.5 py-2 text-sm"
              />
            </div>
          </div>

          <div className="flex items-center justify-between pt-2">
            <div className="flex items-center gap-1.5 text-xs text-slate-500">
              {preferences?.onboarding_completed ? (
                <>
                  <CheckCircle2 className="h-4 w-4 text-emerald-600" />
                  <span>Niche profile active: {preferences.niche_profile_json?.pillars?.length || 4} content pillars configured</span>
                </>
              ) : (
                <>
                  <ShieldAlert className="h-4 w-4 text-amber-500" />
                  <span>Save once to activate your autonomous AI workflow</span>
                </>
              )}
            </div>
            <button
              type="submit"
              disabled={saving}
              className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white px-5 py-2.5 text-xs font-semibold shadow-sm transition"
            >
              <Save className="h-4 w-4" />
              {saving ? "Saving Strategy..." : "Save Automation Setup"}
            </button>
          </div>
        </section>
      </form>
    </div>
  );
}
