"use client";

import React, { useState } from "react";
import {
  CalendarDays,
  Check,
  Edit3,
  Pause,
  Play,
  RefreshCw,
  Send,
  Trash2,
  X,
} from "lucide-react";
import { CreovaItem, creovaApi } from "@/lib/api";

interface ContentCalendarPanelProps {
  items: CreovaItem[];
  weeklyPlan: Record<string, CreovaItem[]>;
  onUpdated: () => Promise<void>;
  onToast: (msg: string, tone?: "success" | "error") => void;
}

const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

const STATUS_BADGES: Record<string, string> = {
  draft: "bg-slate-100 text-slate-700 border-slate-200",
  pending_approval: "bg-amber-50 text-amber-800 border-amber-200",
  scheduled: "bg-indigo-50 text-indigo-700 border-indigo-200",
  queued: "bg-amber-50 text-amber-800 border-amber-200",
  publishing: "bg-sky-50 text-sky-700 border-sky-200",
  published: "bg-emerald-50 text-emerald-700 border-emerald-200",
  failed: "bg-rose-50 text-rose-700 border-rose-200",
  rejected: "bg-rose-100 text-rose-800 border-rose-300",
  skipped: "bg-slate-100 text-slate-600 border-slate-300",
  publish_unknown: "bg-orange-50 text-orange-800 border-orange-200",
  paused: "bg-slate-100 text-slate-600 border-slate-200",
};

export function ContentCalendarPanel({
  items,
  weeklyPlan,
  onUpdated,
  onToast,
}: ContentCalendarPanelProps) {
  const [filterStatus, setFilterStatus] = useState<string>("all");
  const [editingId, setEditingId] = useState<number | null>(null);
  const [editCaption, setEditCaption] = useState("");
  const [editTimeIst, setEditTimeIst] = useState("19:00");
  const [busyId, setBusyId] = useState<number | null>(null);

  const filteredItems = items.filter((it) => {
    if (filterStatus === "all") return true;
    if (filterStatus === "pending_approval") return it.approval_status === "pending_approval";
    return it.publish_status === filterStatus;
  });

  const handleAction = async (id: number, fn: () => Promise<unknown>, okMsg: string) => {
    setBusyId(id);
    try {
      await fn();
      onToast(okMsg, "success");
      await onUpdated();
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Action failed", "error");
    } finally {
      setBusyId(null);
    }
  };

  const startEdit = (item: CreovaItem) => {
    setEditingId(item.id);
    setEditCaption(item.caption);
    const match = (item.scheduled_for_ist || "").match(/(\d{2}:\d{2})/);
    setEditTimeIst(match ? match[1] : "19:00");
  };

  const saveEdit = async (id: number) => {
    await handleAction(
      id,
      () => creovaApi.updateItem(id, { caption: editCaption, publish_time_ist: editTimeIst }),
      `Updated Item #${id}`
    );
    setEditingId(null);
  };

  return (
    <div className="space-y-6">
      {/* Weekly Automatic Publishing Plan */}
      <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
          <div className="flex items-center gap-2">
            <CalendarDays className="h-4 w-4 text-indigo-600" />
            <h2 className="text-base font-semibold text-slate-900">Weekly Automatic Publishing Plan</h2>
          </div>
          <span className="text-xs text-slate-500">Pause, edit, or approve any scheduled slot anytime</span>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-7 gap-2.5">
          {WEEKDAYS.map((day) => {
            const dayItems = weeklyPlan[day] || [];
            return (
              <div key={day} className="rounded-xl border border-slate-200 bg-slate-50/70 p-3 flex flex-col gap-2 min-h-[128px]">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-bold text-slate-800">{day.slice(0, 3)}</span>
                  <span className="text-[11px] text-slate-400">{dayItems.length}</span>
                </div>
                {dayItems.length === 0 ? (
                  <p className="text-[11px] text-slate-400 mt-2">No post scheduled</p>
                ) : (
                  dayItems.slice(0, 3).map((it) => (
                    <div key={it.id} className="rounded-lg bg-white border border-slate-200 p-2 text-[11px] space-y-1">
                      <div className="font-semibold text-slate-800 truncate">{it.title}</div>
                      <div className="flex items-center justify-between text-[10px] text-slate-500">
                        <span className="capitalize">{it.platform}</span>
                        <span>{(it.scheduled_for_ist || "").split(" ")[1] || "IST"}</span>
                      </div>
                      <span
                        className={`inline-block rounded px-1.5 py-0.5 text-[10px] font-medium border ${
                          STATUS_BADGES[it.publish_status] || STATUS_BADGES.scheduled
                        }`}
                      >
                        {it.approval_status === "pending_approval" ? "needs approval" : it.publish_status}
                      </span>
                    </div>
                  ))
                )}
              </div>
            );
          })}
        </div>
      </section>

      {/* Full Content Queue & Calendar Table */}
      <section className="rounded-2xl border border-slate-200 bg-white shadow-sm overflow-hidden">
        <div className="border-b border-slate-200 px-5 py-3.5 flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-base font-semibold text-slate-900">Content Queue & Calendar</h2>
            <p className="text-xs text-slate-500">All scheduled, pending-approval, published, and failed items</p>
          </div>
          <div className="flex flex-wrap gap-1.5">
            {[
              { id: "all", label: "All" },
              { id: "pending_approval", label: "Pending Approval" },
              { id: "scheduled", label: "Scheduled" },
              { id: "published", label: "Published" },
              { id: "rejected", label: "Rejected" },
              { id: "skipped", label: "Skipped" },
              { id: "paused", label: "Paused" },
              { id: "failed", label: "Failed" },
            ].map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => setFilterStatus(tab.id)}
                className={`px-3 py-1 rounded-lg text-xs font-medium border transition ${
                  filterStatus === tab.id
                    ? "bg-slate-900 text-white border-slate-900"
                    : "bg-white text-slate-600 border-slate-200 hover:bg-slate-50"
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>
        </div>

        {filteredItems.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-500">
            No content items in this view yet. Use Mode 1, Mode 2, or Mode 3 above to schedule posts.
          </div>
        ) : (
          <div className="divide-y divide-slate-100">
            {filteredItems.map((item) => {
              const isEditing = editingId === item.id;
              const isBusy = busyId === item.id;
              const isPaused = item.publish_status === "paused";
              const needsApproval = item.approval_status === "pending_approval";

              return (
                <div key={item.id} className="p-4 hover:bg-slate-50/50 transition space-y-2.5">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="space-y-1 max-w-2xl">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-xs font-mono text-slate-400">#{item.id}</span>
                        <span className="text-sm font-semibold text-slate-900">{item.title}</span>
                        <span className="rounded-md bg-slate-100 px-2 py-0.5 text-[11px] font-medium capitalize text-slate-700">
                          {item.platform}
                        </span>
                        <span className="rounded-md bg-indigo-50 px-2 py-0.5 text-[11px] font-medium text-indigo-700">
                          {item.mode.replace("_", " ")}
                        </span>
                        <span
                          className={`rounded-md border px-2 py-0.5 text-[11px] font-semibold ${
                            STATUS_BADGES[item.publish_status] || STATUS_BADGES.scheduled
                          }`}
                        >
                          {item.publish_status}
                        </span>
                        {needsApproval && (
                          <span className="rounded-md border border-amber-300 bg-amber-50 px-2 py-0.5 text-[11px] font-semibold text-amber-800">
                            Approval Required
                          </span>
                        )}
                      </div>

                      {!isEditing ? (
                        <p className="text-xs text-slate-600 whitespace-pre-line line-clamp-3">{item.caption}</p>
                      ) : (
                        <div className="space-y-2 pt-1">
                          <textarea
                            rows={3}
                            value={editCaption}
                            onChange={(e) => setEditCaption(e.target.value)}
                            className="w-full rounded-xl border border-slate-300 p-2.5 text-xs"
                          />
                          <div className="flex items-center gap-2">
                            <input
                              type="time"
                              value={editTimeIst}
                              onChange={(e) => setEditTimeIst(e.target.value)}
                              className="rounded-lg border border-slate-300 px-2 py-1 text-xs"
                            />
                            <button
                              type="button"
                              onClick={() => saveEdit(item.id)}
                              className="inline-flex items-center gap-1 rounded-lg bg-indigo-600 px-3 py-1 text-xs font-semibold text-white"
                            >
                              <Check className="h-3.5 w-3.5" /> Save
                            </button>
                            <button
                              type="button"
                              onClick={() => setEditingId(null)}
                              className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-3 py-1 text-xs text-slate-600"
                            >
                              <X className="h-3.5 w-3.5" /> Cancel
                            </button>
                          </div>
                        </div>
                      )}

                      <div className="flex flex-wrap gap-3 text-[11px] text-slate-500">
                        <span>Slot: {item.scheduled_for_ist || "Unscheduled"}</span>
                        {item.external_post_id && <span>External ID: {item.external_post_id}</span>}
                        {item.last_error && <span className="text-rose-600 font-medium">Error: {item.last_error}</span>}
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center gap-1.5">
                      {needsApproval && (
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() =>
                            handleAction(
                              item.id,
                              () => creovaApi.approveItem(item.id),
                              `Approved Item #${item.id} into publishing queue`
                            )
                          }
                          className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white px-2.5 py-1.5 text-xs font-semibold"
                        >
                          <Check className="h-3.5 w-3.5" /> Approve & Queue
                        </button>
                      )}

                      {item.publish_status !== "published" && (
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() =>
                            handleAction(
                              item.id,
                              () =>
                                creovaApi.updateItem(item.id, {
                                  publish_status: isPaused ? "scheduled" : "paused",
                                }),
                              isPaused ? `Resumed Item #${item.id}` : `Paused Item #${item.id}`
                            )
                          }
                          className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 px-2.5 py-1.5 text-xs font-medium text-slate-700"
                        >
                          {isPaused ? <Play className="h-3.5 w-3.5" /> : <Pause className="h-3.5 w-3.5" />}
                          {isPaused ? "Resume" : "Pause"}
                        </button>
                      )}

                      {!needsApproval && item.publish_status !== "published" && (
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() =>
                            handleAction(
                              item.id,
                              async () => {
                                const res = await creovaApi.publishNow(item.id);
                                if (!res.ok) throw new Error(res.error || "Dispatch failed");
                              },
                              `Dispatched Item #${item.id}`
                            )
                          }
                          className="inline-flex items-center gap-1 rounded-lg border border-indigo-200 bg-indigo-50 hover:bg-indigo-100 px-2.5 py-1.5 text-xs font-semibold text-indigo-700"
                        >
                          <Send className="h-3.5 w-3.5" /> Publish Now
                        </button>
                      )}

                      {item.publish_status === "failed" && (
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() =>
                            handleAction(
                              item.id,
                              async () => {
                                const res = await creovaApi.retryItem(item.id);
                                if (!res.ok) throw new Error(res.error || "Retry failed");
                              },
                              `Retried Item #${item.id}`
                            )
                          }
                          className="inline-flex items-center gap-1 rounded-lg border border-amber-200 bg-amber-50 hover:bg-amber-100 px-2.5 py-1.5 text-xs font-semibold text-amber-800"
                        >
                          <RefreshCw className="h-3.5 w-3.5" /> Retry
                        </button>
                      )}

                      <button
                        type="button"
                        onClick={() => startEdit(item)}
                        className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 p-1.5 text-slate-600"
                        title="Edit"
                      >
                        <Edit3 className="h-3.5 w-3.5" />
                      </button>
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() =>
                          handleAction(item.id, () => creovaApi.deleteItem(item.id), `Deleted Item #${item.id}`)
                        }
                        className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white hover:bg-rose-50 hover:text-rose-600 p-1.5 text-slate-500"
                        title="Delete"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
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
