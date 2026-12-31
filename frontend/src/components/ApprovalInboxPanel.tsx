"use client";

import React, { useState } from "react";
import {
  CalendarClock,
  Check,
  CheckCircle2,
  Edit3,
  FileUp,
  Image as ImageIcon,
  Inbox,
  Loader2,
  ShieldCheck,
  Sparkles,
  Video,
  Wand2,
  X,
  XCircle,
} from "lucide-react";
import { ApprovalRequestItem, CreovaItem, creovaApi } from "@/lib/api";

interface ApprovalInboxPanelProps {
  items: CreovaItem[];
  approvals: ApprovalRequestItem[];
  onUpdated: () => Promise<void>;
  onToast: (msg: string, tone?: "success" | "error") => void;
}

export function ApprovalInboxPanel({ items, approvals, onUpdated, onToast }: ApprovalInboxPanelProps) {
  const [editingId, setEditingId] = useState<number | null>(null);
  const [editCaption, setEditCaption] = useState("");
  const [editHashtags, setEditHashtags] = useState("");
  const [editTime, setEditTime] = useState("09:00");
  const [rescheduleId, setRescheduleId] = useState<number | null>(null);
  const [rescheduleTime, setRescheduleTime] = useState("09:00");
  const [rescheduleDate, setRescheduleDate] = useState("");
  const [busyId, setBusyId] = useState<number | null>(null);
  const [uploadingId, setUploadingId] = useState<number | null>(null);

  const pendingItems = items.filter((it) => it.approval_status === "pending_approval");
  const historyApprovals = approvals.filter((a) => a.status !== "pending").slice(0, 20);

  const startEdit = (item: CreovaItem) => {
    setEditingId(item.id);
    setEditCaption(item.caption);
    setEditHashtags((item.hashtags || []).join(" "));
    const m = (item.scheduled_for_ist || "").match(/(\d{2}:\d{2})/);
    setEditTime(m ? m[1] : "09:00");
  };

  const handleApprove = async (item: CreovaItem, withEdits = false) => {
    setBusyId(item.id);
    try {
      const payload = withEdits
        ? {
            caption: editCaption,
            hashtags: editHashtags
              .split(/\s+/)
              .map((h) => h.trim())
              .filter(Boolean),
            publish_time_ist: editTime,
            timezone_name: item.timezone || "Asia/Kolkata",
          }
        : {};
      await creovaApi.approveItem(item.id, payload);
      setEditingId(null);
      onToast(`Approved ${item.platform} post #${item.id} into the publishing queue!`, "success");
      await onUpdated();
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Approval failed", "error");
    } finally {
      setBusyId(null);
    }
  };

  const handleReject = async (item: CreovaItem) => {
    setBusyId(item.id);
    try {
      await creovaApi.rejectItem(item.id, "Rejected by user in Approval Inbox");
      onToast(`Rejected post #${item.id}. It will never be published.`, "success");
      await onUpdated();
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Reject failed", "error");
    } finally {
      setBusyId(null);
    }
  };

  const handleReplaceMedia = async (itemId: number, e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setUploadingId(itemId);
    try {
      const uploaded = await creovaApi.uploadMedia(file);
      await creovaApi.replaceMedia(itemId, {
        media_path: uploaded.media_path,
        media_url: uploaded.media_url,
        media_type: uploaded.media_type,
      });
      onToast(`Attached ${uploaded.filename} to post #${itemId}.`, "success");
      await onUpdated();
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Media replacement failed", "error");
    } finally {
      setUploadingId(null);
    }
  };

  const handleGenerateAiMedia = async (itemId: number) => {
    setUploadingId(itemId);
    try {
      const res = await creovaApi.generateItemMedia(itemId, true);
      onToast(`Generated AI visual (${res.media.generator_source}) for post #${itemId}.`, "success");
      await onUpdated();
    } catch (err) {
      onToast(err instanceof Error ? err.message : "AI visual generation failed", "error");
    } finally {
      setUploadingId(null);
    }
  };

  const handleGenerateAiVideo = async (itemId: number) => {
    setUploadingId(itemId);
    try {
      const res = await creovaApi.generateItemMedia(itemId, true, {
        media_type: "video",
        voiceover_enabled: true,
        music_enabled: true,
        music_mood: "educational",
        visual_style: "cinematic",
      });
      onToast(`Generated narrated AI Video MP4 (${res.media.generator_source}) for post #${itemId}.`, "success");
      await onUpdated();
    } catch (err) {
      onToast(err instanceof Error ? err.message : "AI video generation failed", "error");
    } finally {
      setUploadingId(null);
    }
  };

  const handleReschedule = async (item: CreovaItem) => {
    setBusyId(item.id);
    try {
      await creovaApi.rescheduleItem(item.id, {
        publish_time_local: rescheduleTime,
        scheduled_date_local: rescheduleDate || undefined,
        timezone_name: item.timezone || "Asia/Kolkata",
      });
      setRescheduleId(null);
      onToast(`Rescheduled post #${item.id} to ${rescheduleTime}.`, "success");
      await onUpdated();
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Reschedule failed", "error");
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="space-y-6">
      <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <div className="h-9 w-9 rounded-xl bg-amber-50 border border-amber-200 text-amber-700 flex items-center justify-center">
            <Inbox className="h-4 w-4" />
          </div>
          <div>
            <h2 className="text-base font-semibold text-slate-900">Approval Inbox</h2>
            <p className="text-xs text-slate-500">
              Review each platform&apos;s post separately. Approve, edit, replace media, reschedule, or reject before the publishing deadline.
            </p>
          </div>
        </div>
        <span className="rounded-full bg-amber-50 border border-amber-200 px-3 py-1 text-xs font-semibold text-amber-800">
          {pendingItems.length} Pending Review
        </span>
      </section>

      {pendingItems.length === 0 ? (
        <div className="rounded-2xl border border-slate-200 bg-white p-10 text-center space-y-2 shadow-sm">
          <CheckCircle2 className="h-8 w-8 text-emerald-500 mx-auto" />
          <p className="text-sm font-semibold text-slate-800">Inbox Zero — No posts waiting for approval</p>
          <p className="text-xs text-slate-500">
            New drafts appear here automatically at your configured daily approval time, or when you trigger the AI workflow.
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
          {pendingItems.map((item) => {
            const isEditing = editingId === item.id;
            const isRescheduling = rescheduleId === item.id;
            const isBusy = busyId === item.id;
            const isVideo = item.media_type === "video" || item.media_type === "reel" || (item.media_url || "").endsWith(".mp4");

            return (
              <article key={item.id} className="rounded-2xl border border-slate-200 bg-white shadow-sm overflow-hidden flex flex-col">
                {/* Header */}
                <div className="border-b border-slate-100 bg-slate-50/80 px-4 py-3 flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span
                      className={`rounded-lg px-2.5 py-1 text-xs font-bold uppercase tracking-wide ${
                        item.platform === "instagram"
                          ? "bg-pink-50 text-pink-700 border border-pink-200"
                          : "bg-sky-50 text-sky-700 border border-sky-200"
                      }`}
                    >
                      {item.platform}
                    </span>
                    <span className="rounded-md bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-700 capitalize">
                      {item.media_type || "post"}
                    </span>
                    {typeof item.quality_score === "number" && (
                      <span className="inline-flex items-center gap-1 rounded-md bg-emerald-50 border border-emerald-200 px-2 py-0.5 text-[11px] font-semibold text-emerald-700">
                        <ShieldCheck className="h-3 w-3" /> QC {item.quality_score}/100
                      </span>
                    )}
                  </div>
                  <span className="text-xs font-medium text-slate-600">
                    Publish: <strong className="text-slate-900">{item.scheduled_for_ist || "Unscheduled"}</strong>
                  </span>
                </div>

                {/* Body Preview */}
                <div className="p-4 space-y-3 flex-1">
                  <div>
                    <div className="text-xs text-slate-400">#{item.id} {item.pillar ? `· ${item.pillar}` : ""}</div>
                    <h3 className="text-sm font-semibold text-slate-900 mt-0.5">{item.title}</h3>
                  </div>

                  {/* Media / Visual Preview */}
                  {item.media_url ? (
                    <div className="rounded-xl border border-slate-200 bg-slate-950/5 overflow-hidden">
                      {isVideo ? (
                        <video src={item.media_url} controls className="w-full max-h-52 object-contain bg-black" />
                      ) : (
                        <img src={item.media_url} alt={item.title} className="w-full max-h-52 object-cover" />
                      )}
                    </div>
                  ) : (
                    <div className="rounded-xl border border-dashed border-slate-200 bg-slate-50 p-3 text-xs text-slate-600 space-y-1">
                      <div className="flex items-center gap-1.5 font-semibold text-slate-700">
                        {item.media_type === "reel" ? <Video className="h-3.5 w-3.5 text-pink-600" /> : <ImageIcon className="h-3.5 w-3.5 text-indigo-600" />}
                        Visual & Media Suggestion
                      </div>
                      <p>{item.visual_suggestion || "Attach an image or Reel MP4, or publish in Sandbox/text mode."}</p>
                    </div>
                  )}

                  {/* Caption / Edit Form */}
                  {!isEditing ? (
                    <div className="rounded-xl bg-slate-50 border border-slate-100 p-3 text-xs text-slate-700 whitespace-pre-line max-h-48 overflow-y-auto">
                      {item.caption}
                    </div>
                  ) : (
                    <div className="space-y-2.5 rounded-xl border border-indigo-200 bg-indigo-50/30 p-3">
                      <label className="block text-[11px] font-semibold text-slate-700">Edit Caption</label>
                      <textarea
                        rows={5}
                        value={editCaption}
                        onChange={(e) => setEditCaption(e.target.value)}
                        className="w-full rounded-xl border border-slate-300 bg-white p-2.5 text-xs"
                      />
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                        <div>
                          <label className="block text-[11px] font-semibold text-slate-700 mb-1">Hashtags</label>
                          <input
                            type="text"
                            value={editHashtags}
                            onChange={(e) => setEditHashtags(e.target.value)}
                            className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                          />
                        </div>
                        <div>
                          <label className="block text-[11px] font-semibold text-slate-700 mb-1">Publish Time</label>
                          <input
                            type="time"
                            value={editTime}
                            onChange={(e) => setEditTime(e.target.value)}
                            className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                          />
                        </div>
                      </div>
                      <div className="flex items-center gap-2 pt-1">
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => handleApprove(item, true)}
                          className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white px-3 py-1.5 text-xs font-semibold"
                        >
                          <Check className="h-3.5 w-3.5" /> Save & Approve
                        </button>
                        <button
                          type="button"
                          onClick={() => setEditingId(null)}
                          className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs text-slate-600"
                        >
                          <X className="h-3.5 w-3.5" /> Cancel
                        </button>
                      </div>
                    </div>
                  )}

                  {/* Hashtags */}
                  {item.hashtags?.length > 0 && (
                    <div className="flex flex-wrap gap-1.5">
                      {item.hashtags.map((tag, idx) => (
                        <span key={idx} className="rounded-md bg-indigo-50 px-2 py-0.5 text-[11px] font-medium text-indigo-700">
                          {tag}
                        </span>
                      ))}
                    </div>
                  )}

                  {/* Reel Script or Carousel Concepts */}
                  {item.platform === "instagram" && (item.reel_script || (item.carousel_slides && item.carousel_slides.length > 0)) && (
                    <details className="rounded-xl border border-slate-200 bg-white p-2.5 text-xs">
                      <summary className="cursor-pointer font-semibold text-slate-700 flex items-center gap-1.5">
                        <Sparkles className="h-3.5 w-3.5 text-indigo-600" /> View Reel Script & Carousel Slides
                      </summary>
                      <div className="mt-2 space-y-2 text-slate-600">
                        {item.reel_script && <p className="whitespace-pre-line">{item.reel_script}</p>}
                        {item.carousel_slides && item.carousel_slides.length > 0 && (
                          <ul className="list-disc pl-4 space-y-0.5">
                            {item.carousel_slides.map((s, idx) => (
                              <li key={idx}>{s}</li>
                            ))}
                          </ul>
                        )}
                      </div>
                    </details>
                  )}

                  {/* Quality Notes */}
                  {item.quality_notes && item.quality_notes.length > 0 && (
                    <div className="text-[11px] text-slate-500">
                      Quality Agent: {item.quality_notes.join(" · ")}
                    </div>
                  )}

                  {/* Inline Reschedule */}
                  {isRescheduling && (
                    <div className="rounded-xl border border-slate-200 bg-slate-50 p-3 flex flex-wrap items-center gap-2">
                      <input
                        type="date"
                        value={rescheduleDate}
                        onChange={(e) => setRescheduleDate(e.target.value)}
                        className="rounded-lg border border-slate-300 bg-white px-2 py-1 text-xs"
                      />
                      <input
                        type="time"
                        value={rescheduleTime}
                        onChange={(e) => setRescheduleTime(e.target.value)}
                        className="rounded-lg border border-slate-300 bg-white px-2 py-1 text-xs"
                      />
                      <button
                        type="button"
                        onClick={() => handleReschedule(item)}
                        className="rounded-lg bg-slate-900 text-white px-3 py-1 text-xs font-semibold"
                      >
                        Apply Slot
                      </button>
                      <button
                        type="button"
                        onClick={() => setRescheduleId(null)}
                        className="rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-xs text-slate-600"
                      >
                        Cancel
                      </button>
                    </div>
                  )}
                </div>

                {/* Action Bar */}
                <div className="border-t border-slate-100 bg-slate-50/70 px-4 py-3 flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <button
                      type="button"
                      disabled={isBusy}
                      onClick={() => handleApprove(item, false)}
                      className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white px-3.5 py-1.5 text-xs font-semibold shadow-sm"
                    >
                      <Check className="h-3.5 w-3.5" /> Approve
                    </button>
                    <button
                      type="button"
                      disabled={isBusy}
                      onClick={() => startEdit(item)}
                      className="inline-flex items-center gap-1 rounded-xl border border-slate-200 bg-white hover:bg-slate-50 px-3 py-1.5 text-xs font-semibold text-slate-700"
                    >
                      <Edit3 className="h-3.5 w-3.5" /> Edit
                    </button>
                    <label className="inline-flex items-center gap-1 cursor-pointer rounded-xl border border-slate-200 bg-white hover:bg-slate-50 px-3 py-1.5 text-xs font-medium text-slate-700">
                      {uploadingId === item.id ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <FileUp className="h-3.5 w-3.5" />}
                      <span>Replace Media</span>
                      <input type="file" accept="image/*,video/*" onChange={(e) => handleReplaceMedia(item.id, e)} className="hidden" />
                    </label>
                    <button
                      type="button"
                      disabled={uploadingId === item.id}
                      onClick={() => handleGenerateAiMedia(item.id)}
                      className="inline-flex items-center gap-1 rounded-xl border border-indigo-200 bg-indigo-50 hover:bg-indigo-100 px-3 py-1.5 text-xs font-semibold text-indigo-700"
                    >
                      <Wand2 className="h-3.5 w-3.5" /> AI Visual
                    </button>
                    <button
                      type="button"
                      disabled={uploadingId === item.id}
                      onClick={() => handleGenerateAiVideo(item.id)}
                      className="inline-flex items-center gap-1 rounded-xl border border-violet-200 bg-violet-50 hover:bg-violet-100 px-3 py-1.5 text-xs font-semibold text-violet-700"
                    >
                      <Video className="h-3.5 w-3.5" /> AI Video
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setRescheduleId(item.id);
                        const m = (item.scheduled_for_ist || "").match(/(\d{2}:\d{2})/);
                        setRescheduleTime(m ? m[1] : "09:00");
                      }}
                      className="inline-flex items-center gap-1 rounded-xl border border-slate-200 bg-white hover:bg-slate-50 px-2.5 py-1.5 text-xs font-medium text-slate-700"
                    >
                      <CalendarClock className="h-3.5 w-3.5" /> Reschedule
                    </button>
                  </div>

                  <button
                    type="button"
                    disabled={isBusy}
                    onClick={() => handleReject(item)}
                    className="inline-flex items-center gap-1 rounded-xl border border-rose-200 bg-rose-50 hover:bg-rose-100 px-3 py-1.5 text-xs font-semibold text-rose-700"
                  >
                    <XCircle className="h-3.5 w-3.5" /> Reject
                  </button>
                </div>
              </article>
            );
          })}
        </div>
      )}

      {/* Approval History */}
      {historyApprovals.length > 0 && (
        <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm space-y-3">
          <h3 className="text-sm font-semibold text-slate-900">Approval Decision History</h3>
          <div className="divide-y divide-slate-100">
            {historyApprovals.map((req) => (
              <div key={req.id} className="py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs">
                <div>
                  <span className="font-semibold text-slate-800 capitalize">{req.platform}</span> ·{" "}
                  <span className="text-slate-700">{req.title || `Item #${req.item_id}`}</span>
                  {req.decision_note && <span className="text-slate-400 ml-2">({req.decision_note})</span>}
                </div>
                <span className="rounded-md bg-slate-100 px-2 py-0.5 text-[11px] font-semibold text-slate-700">
                  {req.status}
                </span>
              </div>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
