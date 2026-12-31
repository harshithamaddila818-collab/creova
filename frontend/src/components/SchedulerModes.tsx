"use client";

import React, { useState } from "react";
import {
  CalendarClock,
  CheckCircle2,
  FileUp,
  Layers,
  Loader2,
  Send,
  ShieldCheck,
  Sparkles,
  Upload,
  Wand2,
} from "lucide-react";
import { CreovaItem, creovaApi } from "@/lib/api";

interface SchedulerModesProps {
  onUpdated: () => Promise<void>;
  onToast: (msg: string, tone?: "success" | "error") => void;
}

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

const SAMPLE_30_DAY_BATCH = Array.from({ length: 7 }, (_, i) => {
  const topics = [
    "Day 1: Why we built CREOVA for creators who want consistent daily publishing without manual effort.",
    "Day 2: Behind the scenes of our 36-hour AI hackathon prototype — from raw idea to live scheduler.",
    "Day 3: One content intake, platform-native Instagram + LinkedIn adaptation.",
    "Day 4: How idempotency keys stop duplicate social posts even when network timeouts happen.",
    "Day 5: Content Queue Automation — batch 30 posts on Sunday, publish every evening at 7:00 PM IST.",
    "Day 6: Why AI-generated drafts require human approval once before entering an auto-publish queue.",
    "Day 7: Weekly Creator Recap — automating distribution so you can focus on building.",
  ];
  return topics[i];
}).join("\n---\n");

export function SchedulerModes({ onUpdated, onToast }: SchedulerModesProps) {
  const [activeMode, setActiveMode] = useState<"campaign" | "mode1" | "mode2" | "mode3">("campaign");
  const [submitting, setSubmitting] = useState(false);

  // Next-Week Campaign Planner state
  const [campTopic, setCampTopic] = useState("AI Learning Buddy for Students");
  const [campContext, setCampContext] = useState("Helping students understand hard concepts with simple step-by-step prompts.");
  const [campDays, setCampDays] = useState(7);
  const [campPlatforms, setCampPlatforms] = useState<string[]>(["instagram", "linkedin"]);
  const [campStartDate, setCampStartDate] = useState("");
  const [campIgTime, setCampIgTime] = useState("09:00");
  const [campLiTime, setCampLiTime] = useState("11:00");
  const [campApproval, setCampApproval] = useState<"already_approved" | "require_approval">("already_approved");
  const [campVideosPerWeek, setCampVideosPerWeek] = useState(2);
  const [campResult, setCampResult] = useState<CreovaItem[] | null>(null);

  // Mode 1 state (matches CREOVA Prototype)
  const [m1Platforms, setM1Platforms] = useState<string[]>(["instagram"]);
  const [m1Title, setM1Title] = useState("");
  const [m1Caption, setM1Caption] = useState("My 36-hour AI hackathon experience!");
  const [m1Freq, setM1Freq] = useState<"daily" | "weekly" | "custom">("daily");
  const [m1Days, setM1Days] = useState<string[]>(["Mon", "Wed", "Fri"]);
  const [m1CustomDate, setM1CustomDate] = useState("");
  const [m1TimeIst, setM1TimeIst] = useState("19:00");
  const [m1Approval, setM1Approval] = useState<"already_approved" | "require_approval">("already_approved");
  const [m1Media, setM1Media] = useState<{ media_path: string; media_url: string; media_type: string; filename: string } | null>(null);
  const [uploading, setUploading] = useState(false);
  const [generatingImg, setGeneratingImg] = useState(false);
  const [sharingNow, setSharingNow] = useState(false);

  // Mode 2 state
  const [m2Platform, setM2Platform] = useState<"instagram" | "linkedin">("instagram");
  const [m2TimeIst, setM2TimeIst] = useState("19:00");
  const [m2StartDate, setM2StartDate] = useState("");
  const [m2Approval, setM2Approval] = useState<"already_approved" | "require_approval">("already_approved");
  const [m2BatchText, setM2BatchText] = useState(SAMPLE_30_DAY_BATCH);

  // Mode 3 state
  // Mode 3 & Video Studio state
  const [m3Topic, setM3Topic] = useState("My 36-hour hackathon experience.");
  const [m3Platforms, setM3Platforms] = useState<string[]>(["instagram", "linkedin"]);
  const [m3TimeIst, setM3TimeIst] = useState("19:00");
  const [m3IncludeVideo, setM3IncludeVideo] = useState(false);
  const [vidVoiceoverEnabled, setVidVoiceoverEnabled] = useState(true);
  const [vidVoice, setVidVoice] = useState("professional_female");
  const [vidLanguage, setVidLanguage] = useState("en");
  const [vidMusicEnabled, setVidMusicEnabled] = useState(true);
  const [vidMusicMood, setVidMusicMood] = useState("educational");
  const [vidVisualStyle, setVidVisualStyle] = useState("cinematic");
  const [vidDuration, setVidDuration] = useState<string>("");
  const [generatingVid, setGeneratingVid] = useState(false);
  const [m3Preview, setM3Preview] = useState<{
    platforms: string[];
    package: {
      title: string;
      instagram_version: string;
      linkedin_version: string;
      hashtags: string[];
      reel_script: string;
    };
    items: CreovaItem[];
  } | null>(null);

  const togglePlatform = (list: string[], setList: (v: string[]) => void, plat: string) => {
    if (list.includes(plat)) {
      if (list.length > 1) setList(list.filter((p) => p !== plat));
    } else {
      setList([...list, plat]);
    }
  };

  const toggleDay = (day: string) => {
    setM1Days((prev) => (prev.includes(day) ? prev.filter((d) => d !== day) : [...prev, day]));
  };

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setUploading(true);
    try {
      const saved = await creovaApi.uploadMedia(file);
      setM1Media(saved);
      onToast(`Uploaded ${saved.filename} (${saved.media_type})`, "success");
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Upload failed", "error");
    } finally {
      setUploading(false);
    }
  };

  const handleGenerateM1AiImage = async () => {
    setGeneratingImg(true);
    try {
      const targetPlat = m1Platforms.includes("instagram") ? "instagram" : "linkedin";
      const gen = await creovaApi.generateMedia({
        title: m1Title || m1Caption.slice(0, 60) || "CREOVA Post",
        caption: m1Caption,
        platform: targetPlat,
        media_type: "image",
        use_remote: true,
      });
      setM1Media({
        filename: gen.filename,
        media_path: gen.media_path,
        media_url: gen.media_url,
        media_type: gen.media_type,
      });
      onToast(`Generated AI visual (${gen.generator_source})!`, "success");
    } catch (err) {
      onToast(err instanceof Error ? err.message : "AI image generation failed", "error");
    } finally {
      setGeneratingImg(false);
    }
  };

  const handleGenerateM1AiVideo = async () => {
    setGeneratingVid(true);
    try {
      const targetPlat = m1Platforms.includes("instagram") ? "instagram" : "linkedin";
      const gen = await creovaApi.generateMedia({
        title: m1Title || m1Caption.slice(0, 60) || "CREOVA Reel",
        caption: m1Caption,
        platform: targetPlat,
        media_type: "video",
        duration_seconds: vidDuration ? Number(vidDuration) : undefined,
        voiceover_enabled: vidVoiceoverEnabled,
        voice: vidVoice,
        language: vidLanguage,
        music_enabled: vidMusicEnabled,
        music_mood: vidMusicMood,
        visual_style: vidVisualStyle,
        use_remote: true,
      });
      setM1Media({
        filename: gen.filename,
        media_path: gen.media_path,
        media_url: gen.media_url,
        media_type: gen.media_type,
      });
      onToast(
        `Generated ${gen.duration_seconds || ""}s AI video (${gen.generator_source}, audio=${gen.has_audio ? "on" : "off"})!`,
        "success"
      );
    } catch (err) {
      onToast(err instanceof Error ? err.message : "AI video generation failed", "error");
    } finally {
      setGeneratingVid(false);
    }
  };

  const handleShareNow = async () => {
    setSharingNow(true);
    try {
      const res = await creovaApi.shareMedia({
        platforms: m1Platforms,
        title: m1Title || m1Caption.slice(0, 60),
        caption: m1Caption,
        media_path: m1Media?.media_path || "",
        media_url: m1Media?.media_url || "",
        media_type: m1Media?.media_type || "",
        publish_now: true,
        publish_time_local: m1TimeIst,
      });
      const okCount = res.results.filter((r) => r.ok).length;
      if (okCount === res.results.length) {
        onToast(`Shared to ${m1Platforms.join(" & ")} successfully!`, "success");
      } else {
        const firstErr = res.results.find((r) => !r.ok)?.error || "Some platform dispatches failed";
        onToast(`${okCount}/${res.results.length} shared. Note: ${firstErr}`, "error");
      }
      await onUpdated();
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Share failed", "error");
    } finally {
      setSharingNow(false);
    }
  };

  const submitMode1 = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    try {
      await creovaApi.scheduleMode1({
        platforms: m1Platforms,
        caption: m1Caption,
        frequency: m1Freq,
        publish_time_ist: m1TimeIst,
        days_of_week: m1Freq === "weekly" ? m1Days : [],
        custom_dates: m1Freq === "custom" && m1CustomDate ? [m1CustomDate] : [],
        approval_mode: m1Approval,
        title: m1Title || m1Caption.slice(0, 60),
        media_path: m1Media?.media_path || "",
        media_url: m1Media?.media_url || "",
        media_type: m1Media?.media_type || "",
      });
      onToast(`Mode 1 schedule saved for ${m1Platforms.join(" & ")} at ${m1TimeIst} IST!`, "success");
      await onUpdated();
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Failed to save schedule", "error");
    } finally {
      setSubmitting(false);
    }
  };

  const submitMode2 = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    try {
      await creovaApi.queueMode2({
        raw_batch_text: m2BatchText,
        default_platform: m2Platform,
        publish_time_ist: m2TimeIst,
        start_date_ist: m2StartDate || undefined,
        approval_mode: m2Approval,
      });
      onToast("Content Queue loaded onto the daily calendar!", "success");
      await onUpdated();
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Failed to queue batch", "error");
    } finally {
      setSubmitting(false);
    }
  };

  const submitMode3 = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    try {
      const res = await creovaApi.generateMode3({
        topic_or_content: m3Topic,
        platforms: m3Platforms,
        frequency: "daily",
        publish_time_ist: m3TimeIst,
        media_path: m1Media?.media_path || "",
        media_url: m1Media?.media_url || "",
        include_video: m3IncludeVideo,
        duration_seconds: vidDuration ? Number(vidDuration) : undefined,
        voiceover_enabled: vidVoiceoverEnabled,
        voice: vidVoice,
        language: vidLanguage,
        music_enabled: vidMusicEnabled,
        music_mood: vidMusicMood,
        visual_style: vidVisualStyle,
      });
      setM3Preview({ platforms: res.platforms || m3Platforms, package: res.package, items: res.items });
      onToast("AI package generated & saved as Pending Approval draft.", "success");
      await onUpdated();
    } catch (err) {
      onToast(err instanceof Error ? err.message : "AI generation failed", "error");
    } finally {
      setSubmitting(false);
    }
  };

  const approveMode3Item = async (itemId: number) => {
    try {
      await creovaApi.approveItem(itemId);
      setM3Preview((prev) =>
        prev
          ? {
            ...prev,
            items: prev.items.map((it) =>
              it.id === itemId ? { ...it, approval_status: "approved", publish_status: "scheduled" } : it
            ),
          }
          : null
      );
      onToast(`Draft #${itemId} approved and moved to automatic publishing queue!`, "success");
      await onUpdated();
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Approval failed", "error");
    }
  };

  const submitCampaign = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    try {
      const res = await creovaApi.planCampaign({
        campaign_topic: campTopic,
        days: campDays,
        platforms: campPlatforms,
        start_date_local: campStartDate || undefined,
        ig_publish_time_local: campIgTime,
        li_publish_time_local: campLiTime,
        timezone_name: "Asia/Kolkata",
        approval_mode: campApproval,
        goal_or_context: campContext,
        videos_per_week: campVideosPerWeek,
        voiceover_enabled: vidVoiceoverEnabled,
        voice: vidVoice,
        language: vidLanguage,
        music_enabled: vidMusicEnabled,
        music_mood: vidMusicMood,
        visual_style: vidVisualStyle,
      });
      setCampResult(res.items);
      onToast(
        `Planned ${res.days}-day campaign starting ${res.start_date_local} (${res.items.length} posts with AI visuals)!`,
        "success"
      );
      await onUpdated();
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Campaign planning failed", "error");
    } finally {
      setSubmitting(false);
    }
  };

  const renderVideoStudioControls = () => (
    <div className="rounded-xl border border-slate-200 bg-slate-50/80 p-3.5 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-xs font-semibold text-slate-800">
          Cinematic Video, Voiceover &amp; Music Controls
        </span>
        <div className="flex flex-wrap items-center gap-4 text-xs">
          <label className="inline-flex items-center gap-1.5 cursor-pointer font-medium text-slate-700">
            <input
              type="checkbox"
              checked={vidVoiceoverEnabled}
              onChange={(e) => setVidVoiceoverEnabled(e.target.checked)}
              className="rounded border-slate-300"
            />
            AI Voiceover
          </label>
          <label className="inline-flex items-center gap-1.5 cursor-pointer font-medium text-slate-700">
            <input
              type="checkbox"
              checked={vidMusicEnabled}
              onChange={(e) => setVidMusicEnabled(e.target.checked)}
              className="rounded border-slate-300"
            />
            Background Music
          </label>
        </div>
      </div>
      <div className="grid grid-cols-2 sm:grid-cols-5 gap-2.5 text-xs">
        <label className="space-y-1">
          <span className="block text-[11px] text-slate-500 font-medium">Voice</span>
          <select
            value={vidVoice}
            disabled={!vidVoiceoverEnabled}
            onChange={(e) => setVidVoice(e.target.value)}
            className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 disabled:opacity-50"
          >
            <option value="professional_female">Aria (Warm Female)</option>
            <option value="professional_male">Marcus (Exec Male)</option>
            <option value="warm_storyteller">Clara (Storyteller)</option>
            <option value="energetic_creator">Leo (Energetic)</option>
          </select>
        </label>
        <label className="space-y-1">
          <span className="block text-[11px] text-slate-500 font-medium">Language</span>
          <select
            value={vidLanguage}
            onChange={(e) => setVidLanguage(e.target.value)}
            className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5"
          >
            <option value="en">English (en)</option>
            <option value="te">Telugu (te)</option>
            <option value="hi">Hindi (hi)</option>
            <option value="ta">Tamil (ta)</option>
          </select>
        </label>
        <label className="space-y-1">
          <span className="block text-[11px] text-slate-500 font-medium">Music Mood</span>
          <select
            value={vidMusicMood}
            disabled={!vidMusicEnabled}
            onChange={(e) => setVidMusicMood(e.target.value)}
            className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 disabled:opacity-50"
          >
            <option value="educational">Educational</option>
            <option value="inspirational">Inspirational</option>
            <option value="technology">Technology</option>
            <option value="professional">Professional</option>
            <option value="energetic">Energetic</option>
          </select>
        </label>
        <label className="space-y-1">
          <span className="block text-[11px] text-slate-500 font-medium">Duration</span>
          <select
            value={vidDuration}
            onChange={(e) => setVidDuration(e.target.value)}
            className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5"
          >
            <option value="">Auto (IG 35s / LI 50s)</option>
            <option value="30">30 seconds</option>
            <option value="35">35 seconds</option>
            <option value="45">45 seconds</option>
            <option value="60">60 seconds</option>
          </select>
        </label>
        <label className="space-y-1">
          <span className="block text-[11px] text-slate-500 font-medium">Visual Style</span>
          <select
            value={vidVisualStyle}
            onChange={(e) => setVidVisualStyle(e.target.value)}
            className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5"
          >
            <option value="cinematic">Cinematic Film</option>
            <option value="warm_studio">Warm Studio</option>
            <option value="tech_future">Tech Future</option>
            <option value="editorial_clean">Editorial Clean</option>
          </select>
        </label>
      </div>
    </div>
  );

  const modeTabs = [
    {
      id: "campaign" as const,
      title: "AI Campaign · Next Week",
      sub: "1 topic → full day-by-day visuals",
      icon: Wand2,
    },
    {
      id: "mode1" as const,
      title: "Mode 1 · Upload & Schedule",
      sub: "Upload once, set IST cadence",
      icon: Upload,
    },
    {
      id: "mode2" as const,
      title: "Mode 2 · Content Queue",
      sub: "Batch 30 posts → 1/day calendar",
      icon: Layers,
    },
    {
      id: "mode3" as const,
      title: "Mode 3 · AI Automation",
      sub: "Generate + 1-time approval gate",
      icon: Sparkles,
    },
  ];

  const batchCount = m2BatchText
    .split(/\r?\n---\r?\n/)
    .map((s) => s.trim())
    .filter(Boolean).length;

  return (
    <section className="rounded-2xl border border-slate-200 bg-white shadow-sm overflow-hidden">
      <div className="border-b border-slate-200 bg-slate-50/80 px-5 py-3.5 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-base font-semibold text-slate-900">CREOVA Autonomous Scheduler</h2>
          <p className="text-xs text-slate-500">Choose how content enters your automated publishing engine</p>
        </div>
        <div className="flex flex-wrap gap-2">
          {modeTabs.map((tab) => {
            const Icon = tab.icon;
            const active = activeMode === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                onClick={() => setActiveMode(tab.id)}
                className={`flex items-center gap-2 rounded-xl px-3.5 py-2 text-left transition border ${active
                    ? "bg-indigo-600 text-white border-indigo-600 shadow-sm"
                    : "bg-white text-slate-700 border-slate-200 hover:border-indigo-300"
                  }`}
              >
                <Icon className="h-4 w-4 shrink-0" />
                <div>
                  <div className="text-xs font-semibold leading-tight">{tab.title}</div>
                  <div className={`text-[11px] leading-tight ${active ? "text-indigo-100" : "text-slate-400"}`}>
                    {tab.sub}
                  </div>
                </div>
              </button>
            );
          })}
        </div>
      </div>

      <div className="p-5">
        {activeMode === "campaign" && (
          <div className="space-y-5">
            <form onSubmit={submitCampaign} className="space-y-4">
              <div className="rounded-xl border border-indigo-200 bg-indigo-50/70 px-4 py-2.5 text-xs text-indigo-950">
                <strong>One-Topic Autonomous Campaign:</strong> Enter a single campaign topic for next week. CREOVA writes distinct daily captions for each platform, generates image prompts &amp; platform-sized AI visuals automatically (so Instagram never fails for missing media), and schedules every day on your calendar.
              </div>

              <div className="grid grid-cols-1 md:grid-cols-12 gap-4">
                <div className="md:col-span-6 space-y-3">
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">Campaign Topic</label>
                    <input
                      type="text"
                      required
                      value={campTopic}
                      onChange={(e) => setCampTopic(e.target.value)}
                      placeholder='e.g., "AI Learning Buddy for Students"'
                      className="w-full rounded-xl border border-slate-200 px-3.5 py-2 text-sm focus:border-indigo-500 focus:outline-none"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">Goal or Extra Context (optional)</label>
                    <textarea
                      rows={2}
                      value={campContext}
                      onChange={(e) => setCampContext(e.target.value)}
                      className="w-full rounded-xl border border-slate-200 px-3.5 py-2 text-xs focus:border-indigo-500 focus:outline-none"
                    />
                  </div>
                </div>

                <div className="md:col-span-6 grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">Duration (Days)</label>
                    <select
                      value={campDays}
                      onChange={(e) => setCampDays(Number(e.target.value))}
                      className="w-full rounded-xl border border-slate-200 px-3 py-2 text-xs bg-white"
                    >
                      <option value={5}>5 Days (Weekdays)</option>
                      <option value={7}>7 Days (Full Next Week)</option>
                      <option value={14}>14 Days (2 Weeks)</option>
                      <option value={30}>30 Days (Full Month)</option>
                    </select>
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">Start Date (blank = tomorrow)</label>
                    <input
                      type="date"
                      value={campStartDate}
                      onChange={(e) => setCampStartDate(e.target.value)}
                      className="w-full rounded-xl border border-slate-200 px-3 py-2 text-xs"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">Instagram Time</label>
                    <input
                      type="time"
                      value={campIgTime}
                      onChange={(e) => setCampIgTime(e.target.value)}
                      className="w-full rounded-xl border border-slate-200 px-3 py-2 text-xs"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">LinkedIn Time</label>
                    <input
                      type="time"
                      value={campLiTime}
                      onChange={(e) => setCampLiTime(e.target.value)}
                      className="w-full rounded-xl border border-slate-200 px-3 py-2 text-xs"
                    />
                  </div>
                  <div className="col-span-2 flex flex-wrap items-center justify-between gap-2 pt-1">
                    <div className="flex gap-2">
                      {(["instagram", "linkedin"] as const).map((plat) => (
                        <button
                          key={plat}
                          type="button"
                          onClick={() => togglePlatform(campPlatforms, setCampPlatforms, plat)}
                          className={`px-3 py-1.5 rounded-lg text-xs font-semibold border ${campPlatforms.includes(plat)
                              ? "bg-slate-900 text-white border-slate-900"
                              : "bg-white text-slate-600 border-slate-200"
                            }`}
                        >
                          {plat === "instagram" ? "Instagram" : "LinkedIn"}
                        </button>
                      ))}
                    </div>
                    <select
                      value={campVideosPerWeek}
                      onChange={(e) => setCampVideosPerWeek(Number(e.target.value))}
                      className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs"
                      title="MP4 Videos / Reels per week"
                    >
                      <option value={0}>0 Videos / Week (Images Only)</option>
                      <option value={1}>1 Video / Week</option>
                      <option value={2}>2 Videos / Week (Recommended)</option>
                      <option value={3}>3 Videos / Week</option>
                    </select>
                    <select
                      value={campApproval}
                      onChange={(e) => setCampApproval(e.target.value as "already_approved" | "require_approval")}
                      className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs"
                    >
                      <option value="already_approved">Auto-Publish Ready</option>
                      <option value="require_approval">Review in Approval Inbox</option>
                    </select>
                  </div>
                </div>
              </div>

              {campVideosPerWeek > 0 && renderVideoStudioControls()}

              <div className="flex justify-end">
                <button
                  type="submit"
                  disabled={submitting}
                  className="rounded-xl bg-indigo-600 hover:bg-indigo-700 disabled:opacity-60 text-white text-sm font-semibold px-5 py-2.5 flex items-center gap-2 shadow-sm"
                >
                  {submitting ? <Loader2 className="h-4 w-4 animate-spin" /> : <Wand2 className="h-4 w-4" />}
                  Generate {campDays}-Day Campaign + AI Visuals
                </button>
              </div>
            </form>

            {campResult && campResult.length > 0 && (
              <div className="rounded-2xl border border-slate-200 bg-slate-50/70 p-4 space-y-3">
                <div className="text-xs font-semibold text-slate-800">
                  Generated {campResult.length} Scheduled Campaign Post(s) with AI Images:
                </div>
                <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
                  {campResult.map((it) => (
                    <div key={it.id} className="rounded-xl border border-slate-200 bg-white p-3 space-y-2 text-xs">
                      <div className="flex items-center justify-between">
                        <span className="font-bold uppercase text-[10px] text-indigo-700">
                          {it.platform} · {it.media_type}
                        </span>
                        <span className="text-[11px] text-slate-500">{it.scheduled_for_ist}</span>
                      </div>
                      {it.media_url && (it.media_type === "reel" || it.media_type === "video" || it.media_url.endsWith(".mp4")) ? (
                        <video
                          src={it.media_url}
                          controls
                          className="w-full h-40 object-cover rounded-lg border border-slate-100 bg-black"
                        />
                      ) : it.media_url ? (
                        <img
                          src={it.media_url}
                          alt={it.title}
                          className="w-full h-36 object-cover rounded-lg border border-slate-100"
                        />
                      ) : null}
                      <div className="font-semibold text-slate-900 line-clamp-1">{it.title}</div>
                      <p className="text-slate-600 line-clamp-3 whitespace-pre-line">{it.caption}</p>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}

        {activeMode === "mode1" && (
          <form onSubmit={submitMode1} className="grid grid-cols-1 lg:grid-cols-12 gap-6">
            <div className="lg:col-span-8 space-y-5">
              <div>
                <label className="block text-xs font-semibold uppercase tracking-wider text-slate-500 mb-2">
                  1. Select platform
                </label>
                <div className="flex flex-wrap gap-2.5">
                  {(["instagram", "linkedin"] as const).map((plat) => {
                    const selected = m1Platforms.includes(plat);
                    return (
                      <button
                        key={plat}
                        type="button"
                        onClick={() => togglePlatform(m1Platforms, setM1Platforms, plat)}
                        className={`px-4 py-2 rounded-xl text-sm font-medium border transition ${selected
                            ? "bg-slate-900 text-white border-slate-900"
                            : "bg-white text-slate-700 border-slate-200 hover:bg-slate-50"
                          }`}
                      >
                        {plat === "instagram" ? "Instagram" : "LinkedIn"}
                      </button>
                    );
                  })}
                </div>
              </div>

              <div className="space-y-3">
                <label className="block text-xs font-semibold uppercase tracking-wider text-slate-500">
                  2. Your content & media
                </label>
                <input
                  type="text"
                  value={m1Title}
                  onChange={(e) => setM1Title(e.target.value)}
                  placeholder="Optional title (e.g., 36-Hour Hackathon Reel)"
                  className="w-full rounded-xl border border-slate-200 px-3.5 py-2 text-sm focus:border-indigo-500 focus:outline-none"
                />
                <textarea
                  rows={4}
                  required
                  value={m1Caption}
                  onChange={(e) => setM1Caption(e.target.value)}
                  placeholder="Enter your ready-to-publish caption..."
                  className="w-full rounded-xl border border-slate-200 px-3.5 py-2.5 text-sm focus:border-indigo-500 focus:outline-none"
                />
                <div className="flex flex-wrap items-center gap-3">
                  <label className="inline-flex items-center gap-2 cursor-pointer rounded-xl border border-dashed border-slate-300 bg-slate-50 px-3.5 py-2 text-xs font-medium text-slate-700 hover:border-indigo-400 hover:bg-indigo-50/40">
                    {uploading ? <Loader2 className="h-4 w-4 animate-spin" /> : <FileUp className="h-4 w-4" />}
                    <span>{uploading ? "Uploading..." : "Upload Image / Reel Video"}</span>
                    <input type="file" accept="image/*,video/*" onChange={handleFileUpload} className="hidden" />
                  </label>
                  <button
                    type="button"
                    disabled={generatingImg || generatingVid}
                    onClick={handleGenerateM1AiImage}
                    className="inline-flex items-center gap-2 rounded-xl border border-indigo-200 bg-indigo-50 hover:bg-indigo-100 px-3.5 py-2 text-xs font-semibold text-indigo-700"
                  >
                    {generatingImg ? <Loader2 className="h-4 w-4 animate-spin" /> : <Wand2 className="h-4 w-4" />}
                    <span>{generatingImg ? "Generating Visual..." : "Generate AI Image"}</span>
                  </button>
                  <button
                    type="button"
                    disabled={generatingVid || generatingImg}
                    onClick={handleGenerateM1AiVideo}
                    className="inline-flex items-center gap-2 rounded-xl border border-violet-200 bg-violet-50 hover:bg-violet-100 px-3.5 py-2 text-xs font-semibold text-violet-700"
                  >
                    {generatingVid ? <Loader2 className="h-4 w-4 animate-spin" /> : <Sparkles className="h-4 w-4" />}
                    <span>{generatingVid ? "Rendering AI Video..." : "Generate AI Video (MP4)"}</span>
                  </button>
                  {m1Media && (
                    <span className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-50 border border-emerald-200 px-2.5 py-1 text-xs font-medium text-emerald-700">
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      {m1Media.filename} ({m1Media.media_type})
                    </span>
                  )}
                </div>
                <details className="rounded-xl border border-violet-200/80 bg-violet-50/30 px-3 py-2 text-xs">
                  <summary className="cursor-pointer font-semibold text-violet-800 select-none">
                    Video Studio Settings (Voiceover, Language, Music Mood, Duration &amp; Style)
                  </summary>
                  <div className="mt-2.5">{renderVideoStudioControls()}</div>
                </details>
                {m1Media?.media_url &&
                  (m1Media.media_type === "video" ||
                  m1Media.media_type === "reel" ||
                  m1Media.media_url.endsWith(".mp4") ? (
                    <div className="rounded-xl border border-slate-200 bg-black p-2 inline-block">
                      <video src={m1Media.media_url} controls className="max-h-56 rounded-lg object-contain" />
                    </div>
                  ) : m1Media.media_type === "image" ? (
                    <div className="rounded-xl border border-slate-200 bg-slate-50 p-2 inline-block">
                      <img src={m1Media.media_url} alt="Generated preview" className="max-h-44 rounded-lg object-contain" />
                    </div>
                  ) : null)}
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
                <div>
                  <label className="block text-xs font-semibold uppercase tracking-wider text-slate-500 mb-2">
                    3. Publishing frequency
                  </label>
                  <div className="flex flex-wrap gap-2">
                    {(
                      [
                        { id: "daily", label: "Every day" },
                        { id: "weekly", label: "Every week" },
                        { id: "custom", label: "Custom schedule" },
                      ] as const
                    ).map((f) => (
                      <button
                        key={f.id}
                        type="button"
                        onClick={() => setM1Freq(f.id)}
                        className={`px-3 py-1.5 rounded-lg text-xs font-medium border transition ${m1Freq === f.id
                            ? "bg-indigo-50 text-indigo-700 border-indigo-300"
                            : "bg-white text-slate-600 border-slate-200 hover:bg-slate-50"
                          }`}
                      >
                        {f.label}
                      </button>
                    ))}
                  </div>
                  {m1Freq === "weekly" && (
                    <div className="mt-2.5 flex flex-wrap gap-1.5">
                      {WEEKDAYS.map((d) => (
                        <button
                          key={d}
                          type="button"
                          onClick={() => toggleDay(d)}
                          className={`px-2.5 py-1 rounded-md text-xs font-medium border ${m1Days.includes(d)
                              ? "bg-slate-900 text-white border-slate-900"
                              : "bg-white text-slate-600 border-slate-200"
                            }`}
                        >
                          {d}
                        </button>
                      ))}
                    </div>
                  )}
                  {m1Freq === "custom" && (
                    <input
                      type="date"
                      value={m1CustomDate}
                      onChange={(e) => setM1CustomDate(e.target.value)}
                      className="mt-2.5 w-full rounded-lg border border-slate-200 px-3 py-1.5 text-xs"
                    />
                  )}
                </div>

                <div>
                  <label className="block text-xs font-semibold uppercase tracking-wider text-slate-500 mb-2">
                    4. Publishing time (IST)
                  </label>
                  <div className="flex items-center gap-2">
                    <input
                      type="time"
                      value={m1TimeIst}
                      onChange={(e) => setM1TimeIst(e.target.value)}
                      className="rounded-xl border border-slate-200 px-3 py-2 text-sm font-medium"
                    />
                    {["09:00", "18:00", "19:00"].map((preset) => (
                      <button
                        key={preset}
                        type="button"
                        onClick={() => setM1TimeIst(preset)}
                        className={`px-2.5 py-1.5 rounded-lg text-xs border ${m1TimeIst === preset
                            ? "bg-indigo-50 border-indigo-300 text-indigo-700 font-semibold"
                            : "border-slate-200 text-slate-600"
                          }`}
                      >
                        {preset}
                      </button>
                    ))}
                  </div>
                </div>
              </div>

              <div>
                <label className="block text-xs font-semibold uppercase tracking-wider text-slate-500 mb-2">
                  5. Content approval
                </label>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                  <button
                    type="button"
                    onClick={() => setM1Approval("already_approved")}
                    className={`rounded-xl border p-3 text-left transition ${m1Approval === "already_approved"
                        ? "border-emerald-500 bg-emerald-50/70 text-emerald-900"
                        : "border-slate-200 bg-white text-slate-700"
                      }`}
                  >
                    <div className="text-xs font-semibold">Already approved – Ready to publish</div>
                    <div className="text-[11px] opacity-75 mt-0.5">CREOVA dispatches automatically at IST slot</div>
                  </button>
                  <button
                    type="button"
                    onClick={() => setM1Approval("require_approval")}
                    className={`rounded-xl border p-3 text-left transition ${m1Approval === "require_approval"
                        ? "border-amber-500 bg-amber-50/70 text-amber-900"
                        : "border-slate-200 bg-white text-slate-700"
                      }`}
                  >
                    <div className="text-xs font-semibold">Require my approval before publishing</div>
                    <div className="text-[11px] opacity-75 mt-0.5">Held in queue until you confirm</div>
                  </button>
                </div>
              </div>
            </div>

            <div className="lg:col-span-4">
              <div className="rounded-2xl border border-slate-200 bg-slate-50 p-4 space-y-4 sticky top-4">
                <div className="flex items-center gap-2 text-sm font-semibold text-slate-900">
                  <CalendarClock className="h-4 w-4 text-indigo-600" />
                  Schedule summary
                </div>
                <dl className="space-y-2.5 text-xs">
                  <div className="flex justify-between">
                    <dt className="text-slate-500">Platform:</dt>
                    <dd className="font-semibold text-slate-900 capitalize">{m1Platforms.join(", ")}</dd>
                  </div>
                  <div className="flex justify-between">
                    <dt className="text-slate-500">Frequency:</dt>
                    <dd className="font-semibold text-slate-900 capitalize">{m1Freq}</dd>
                  </div>
                  <div className="flex justify-between">
                    <dt className="text-slate-500">Time:</dt>
                    <dd className="font-semibold text-slate-900">{m1TimeIst} IST</dd>
                  </div>
                  <div className="flex justify-between">
                    <dt className="text-slate-500">Approval:</dt>
                    <dd
                      className={`font-semibold ${m1Approval === "already_approved" ? "text-emerald-700" : "text-amber-700"
                        }`}
                    >
                      {m1Approval === "already_approved" ? "Approved" : "Approval Required"}
                    </dd>
                  </div>
                </dl>
                <button
                  type="submit"
                  disabled={submitting}
                  className="w-full rounded-xl bg-indigo-600 hover:bg-indigo-700 disabled:opacity-60 text-white text-sm font-semibold py-2.5 px-4 transition flex items-center justify-center gap-2 shadow-sm"
                >
                  {submitting && <Loader2 className="h-4 w-4 animate-spin" />}
                  Save & Activate Schedule
                </button>
                <button
                  type="button"
                  disabled={sharingNow}
                  onClick={handleShareNow}
                  className="w-full rounded-xl border border-slate-300 bg-white hover:bg-slate-100 disabled:opacity-60 text-slate-900 text-xs font-semibold py-2 px-4 transition flex items-center justify-center gap-2"
                >
                  {sharingNow ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Send className="h-3.5 w-3.5" />}
                  Share Now to {m1Platforms.map((p) => (p === "instagram" ? "Instagram" : "LinkedIn")).join(" & ")}
                </button>
                <p className="text-[11px] text-slate-500 leading-relaxed">
                  Real APScheduler + Idempotent Publishing Engine: stores this schedule in SQLite and dispatches at your IST time.
                </p>
              </div>
            </div>
          </form>
        )}

        {activeMode === "mode2" && (
          <form onSubmit={submitMode2} className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h3 className="text-sm font-semibold text-slate-900">Mode 2 — Content Queue Automation (Up to 30+ Posts)</h3>
                <p className="text-xs text-slate-500">
                  Separate posts with <code className="bg-slate-100 px-1 rounded">---</code> on its own line. CREOVA assigns 1 post per day onto your Content Calendar.
                </p>
              </div>
              <span className="rounded-full bg-indigo-50 border border-indigo-200 px-3 py-1 text-xs font-semibold text-indigo-700">
                {batchCount} post(s) detected
              </span>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
              <div>
                <label className="block text-xs font-medium text-slate-600 mb-1">Default Platform</label>
                <select
                  value={m2Platform}
                  onChange={(e) => setM2Platform(e.target.value as "instagram" | "linkedin")}
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm bg-white"
                >
                  <option value="instagram">Instagram</option>
                  <option value="linkedin">LinkedIn</option>
                </select>
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-600 mb-1">Daily Time (IST)</label>
                <input
                  type="time"
                  value={m2TimeIst}
                  onChange={(e) => setM2TimeIst(e.target.value)}
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-600 mb-1">Start Date (IST)</label>
                <input
                  type="date"
                  value={m2StartDate}
                  onChange={(e) => setM2StartDate(e.target.value)}
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-600 mb-1">Approval Mode</label>
                <select
                  value={m2Approval}
                  onChange={(e) => setM2Approval(e.target.value as "already_approved" | "require_approval")}
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm bg-white"
                >
                  <option value="already_approved">Already approved</option>
                  <option value="require_approval">Require approval</option>
                </select>
              </div>
            </div>

            <textarea
              rows={8}
              value={m2BatchText}
              onChange={(e) => setM2BatchText(e.target.value)}
              placeholder="Paste up to 30 posts separated by ---"
              className="w-full rounded-xl border border-slate-200 p-3.5 text-sm font-mono focus:border-indigo-500 focus:outline-none"
            />

            <div className="flex justify-end">
              <button
                type="submit"
                disabled={submitting || batchCount === 0}
                className="rounded-xl bg-indigo-600 hover:bg-indigo-700 disabled:opacity-60 text-white text-sm font-semibold px-5 py-2.5 flex items-center gap-2"
              >
                {submitting && <Loader2 className="h-4 w-4 animate-spin" />}
                Assign {batchCount} Post(s) to Daily Calendar
              </button>
            </div>
          </form>
        )}

        {activeMode === "mode3" && (
          <div className="space-y-5">
            <form onSubmit={submitMode3} className="space-y-4">
              <div className="rounded-xl border border-amber-200 bg-amber-50/70 px-4 py-2.5 flex items-center gap-2.5 text-xs text-amber-900">
                <ShieldCheck className="h-4 w-4 text-amber-700 shrink-0" />
                <span>
                  <strong>Safety Rule:</strong> Mode 3 AI-generated content is always saved as{" "}
                  <strong>Pending Approval</strong> and requires your explicit approval once before entering the automatic publishing queue.
                </span>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-12 gap-4">
                <div className="md:col-span-7">
                  <label className="block text-xs font-semibold text-slate-600 mb-1.5">
                    Topic or Raw Content
                  </label>
                  <textarea
                    rows={3}
                    required
                    value={m3Topic}
                    onChange={(e) => setM3Topic(e.target.value)}
                    placeholder='e.g. "My 36-hour hackathon experience."'
                    className="w-full rounded-xl border border-slate-200 px-3.5 py-2.5 text-sm focus:border-indigo-500 focus:outline-none"
                  />
                </div>
                <div className="md:col-span-3">
                  <label className="block text-xs font-semibold text-slate-600 mb-1.5">Target Platforms</label>
                  <div className="flex flex-col gap-2">
                    {(["instagram", "linkedin"] as const).map((plat) => (
                      <button
                        key={plat}
                        type="button"
                        onClick={() => togglePlatform(m3Platforms, setM3Platforms, plat)}
                        className={`px-3 py-2 rounded-xl text-xs font-semibold border text-left ${m3Platforms.includes(plat)
                            ? "bg-slate-900 text-white border-slate-900"
                            : "bg-white text-slate-700 border-slate-200"
                          }`}
                      >
                        {plat === "instagram" ? "Instagram" : "LinkedIn"}
                      </button>
                    ))}
                    <label className="inline-flex items-center gap-1.5 text-[11px] text-slate-600 pt-1 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={m3IncludeVideo}
                        onChange={(e) => setM3IncludeVideo(e.target.checked)}
                        className="rounded border-slate-300"
                      />
                      Generate Video / Reel + Script
                    </label>
                  </div>
                </div>
                <div className="md:col-span-2">
                  <label className="block text-xs font-semibold text-slate-600 mb-1.5">Target Time (IST)</label>
                  <input
                    type="time"
                    value={m3TimeIst}
                    onChange={(e) => setM3TimeIst(e.target.value)}
                    className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm"
                  />
                </div>
              </div>

              {renderVideoStudioControls()}

              <div className="flex justify-end">
                <button
                  type="submit"
                  disabled={submitting}
                  className="rounded-xl bg-indigo-600 hover:bg-indigo-700 disabled:opacity-60 text-white text-sm font-semibold px-5 py-2.5 flex items-center gap-2"
                >
                  {submitting ? <Loader2 className="h-4 w-4 animate-spin" /> : <Sparkles className="h-4 w-4" />}
                  Generate Multi-Platform Drafts
                </button>
              </div>
            </form>

            {m3Preview && (
              <div className="rounded-2xl border border-indigo-200 bg-indigo-50/40 p-4 space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h4 className="text-sm font-semibold text-slate-900">Generated Package: {m3Preview.package.title}</h4>
                    <div className="flex flex-wrap gap-1.5 mt-1">
                      {m3Preview.package.hashtags.map((tag) => (
                        <span key={tag} className="text-[11px] bg-white border border-indigo-200 text-indigo-700 px-2 py-0.5 rounded-full">
                          {tag}
                        </span>
                      ))}
                    </div>
                  </div>
                </div>

                <div
                  className={`grid grid-cols-1 gap-3 ${m3Preview.items.length > 1 || (m3IncludeVideo && m3Preview.package.reel_script)
                      ? "md:grid-cols-2 lg:grid-cols-3"
                      : "md:grid-cols-1"
                    }`}
                >
                  {m3Preview.items.map((item) => {
                    const isVid = item.media_type === "reel" || item.media_type === "video" || (item.media_url || "").endsWith(".mp4");
                    return (
                      <div key={item.id} className="rounded-xl bg-white border border-slate-200 p-3 space-y-2">
                        <div className="text-xs font-semibold text-slate-500 capitalize">
                          {item.platform} Post &amp; {isVid ? "Video" : "Visual"}
                        </div>
                        {item.media_url && isVid ? (
                          <video
                            src={item.media_url}
                            controls
                            className="w-full max-h-56 rounded-lg object-cover border border-slate-100 bg-black"
                          />
                        ) : item.media_url ? (
                          <img
                            src={item.media_url}
                            alt={`${item.platform} AI Visual`}
                            className="w-full max-h-56 rounded-lg object-cover border border-slate-100"
                          />
                        ) : null}
                        <p className="text-xs text-slate-800 whitespace-pre-wrap">{item.caption}</p>
                      </div>
                    );
                  })}

                  {m3Preview.items.some((i) => i.platform === "instagram") && m3Preview.package.reel_script && (
                    <div className="rounded-xl bg-white border border-slate-200 p-3">
                      <div className="text-xs font-semibold text-slate-500 mb-1">30s Reel Script</div>
                      <p className="text-xs text-slate-800 whitespace-pre-wrap">{m3Preview.package.reel_script}</p>
                    </div>
                  )}
                </div>

                <div className="flex flex-wrap gap-2">
                  {m3Preview.items.map((item) => (
                    <button
                      key={item.id}
                      type="button"
                      disabled={item.approval_status === "approved"}
                      onClick={() => approveMode3Item(item.id)}
                      className={`rounded-xl px-4 py-2 text-xs font-semibold transition flex items-center gap-1.5 ${item.approval_status === "approved"
                          ? "bg-emerald-100 text-emerald-800 border border-emerald-200 cursor-default"
                          : "bg-emerald-600 hover:bg-emerald-700 text-white"
                        }`}
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      {item.approval_status === "approved"
                        ? `${item.platform.toUpperCase()} Approved & Queued`
                        : `Approve ${item.platform.toUpperCase()} Draft (#${item.id})`}
                    </button>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </section>
  );
}
