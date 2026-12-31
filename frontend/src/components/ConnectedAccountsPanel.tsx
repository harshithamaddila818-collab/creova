"use client";

import React, { useEffect, useState } from "react";
import { CheckCircle2, FileUp, KeyRound, Link2, LogIn, ShieldCheck, Sparkles, Unlink, UserPlus } from "lucide-react";
import { ConnectedAccount, CreovaUser, creovaApi, setAuthToken } from "@/lib/api";

interface ConnectedAccountsPanelProps {
  user: CreovaUser | undefined;
  accounts: ConnectedAccount[];
  connectors: Record<string, { connected: boolean; mode: string; account?: ConnectedAccount | null }> | undefined;
  onUpdated: () => Promise<void>;
  onToast: (msg: string, tone?: "success" | "error") => void;
}

export function ConnectedAccountsPanel({
  user,
  accounts,
  connectors,
  onUpdated,
  onToast,
}: ConnectedAccountsPanelProps) {
  const [authMode, setAuthMode] = useState<"login" | "register">("register");
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [password, setPassword] = useState("");
  const [authBusy, setAuthBusy] = useState(false);

  const [igMode, setIgMode] = useState<"sandbox" | "official_api" | "publora">("sandbox");
  const [igHandle, setIgHandle] = useState("@creova_creator");
  const [igAccountId, setIgAccountId] = useState("");
  const [igToken, setIgToken] = useState("");

  const [liMode, setLiMode] = useState<"sandbox" | "official_api" | "publora">("sandbox");
  const [liHandle, setLiHandle] = useState("CREOVA Creator");
  const [liUrn, setLiUrn] = useState("");
  const [liToken, setLiToken] = useState("");
  const [busyPlat, setBusyPlat] = useState<string | null>(null);
  const [brandLabel, setBrandLabel] = useState("CREOVA");
  const [logoUrl, setLogoUrl] = useState("");
  const [brandBusy, setBrandBusy] = useState(false);

  useEffect(() => {
    creovaApi
      .getBrand()
      .then((b) => {
        setBrandLabel(b.brand_label || "CREOVA");
        setLogoUrl(b.logo_url || "");
      })
      .catch(() => {});
  }, []);

  const handleSaveWatermark = async (e: React.FormEvent) => {
    e.preventDefault();
    setBrandBusy(true);
    try {
      const res = await creovaApi.setBrandWatermark(brandLabel);
      onToast(`Saved watermark '${res.brand_label}' for generated images & videos.`, "success");
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Failed to save watermark", "error");
    } finally {
      setBrandBusy(false);
    }
  };

  const handleUploadLogo = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setBrandBusy(true);
    try {
      const res = await creovaApi.uploadBrandLogo(file);
      setLogoUrl(`${res.logo_url}?t=${Date.now()}`);
      onToast("Uploaded custom brand logo for all future images & videos!", "success");
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Logo upload failed", "error");
    } finally {
      setBrandBusy(false);
    }
  };

  const igAccount = accounts.find((a) => a.platform === "instagram");
  const liAccount = accounts.find((a) => a.platform === "linkedin");

  const handleAuthSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setAuthBusy(true);
    try {
      const res =
        authMode === "register"
          ? await creovaApi.register({ email, name, password })
          : await creovaApi.login({ email, password });
      setAuthToken(res.token);
      onToast(`Signed in as ${res.user.name} (${res.user.email})`, "success");
      setPassword("");
      await onUpdated();
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Authentication failed", "error");
    } finally {
      setAuthBusy(false);
    }
  };

  const handleConnect = async (platform: "instagram" | "linkedin") => {
    setBusyPlat(platform);
    try {
      if (platform === "instagram") {
        await creovaApi.connectAccount({
          platform: "instagram",
          connection_mode: igMode,
          account_name: "Instagram Creator",
          account_handle: igHandle,
          external_account_id: igAccountId,
          access_token: igToken,
        });
        setIgToken("");
      } else {
        await creovaApi.connectAccount({
          platform: "linkedin",
          connection_mode: liMode,
          account_name: liHandle,
          account_handle: liHandle,
          external_account_id: liUrn,
          access_token: liToken,
        });
        setLiToken("");
      }
      onToast(`Connected ${platform} (${platform === "instagram" ? igMode : liMode}).`, "success");
      await onUpdated();
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Connection failed", "error");
    } finally {
      setBusyPlat(null);
    }
  };

  const handleDisconnect = async (platform: "instagram" | "linkedin") => {
    setBusyPlat(platform);
    try {
      await creovaApi.disconnectAccount(platform);
      onToast(`Disconnected ${platform}.`, "success");
      await onUpdated();
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Disconnect failed", "error");
    } finally {
      setBusyPlat(null);
    }
  };

  return (
    <div className="space-y-6">
      {/* User Profile & Session */}
      <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm grid grid-cols-1 lg:grid-cols-12 gap-6">
        <div className="lg:col-span-5 space-y-2">
          <div className="flex items-center gap-2 text-sm font-semibold text-slate-900">
            <ShieldCheck className="h-4 w-4 text-indigo-600" />
            Creator Account & Security
          </div>
          <p className="text-xs text-slate-600">
            Signed in as <strong>{user?.name || "CREOVA Creator"}</strong> ({user?.email || "creator@creova.ai"}).
          </p>
          <p className="text-xs text-slate-500">
            CREOVA never stores raw social media passwords. OAuth access tokens are encrypted at rest before persistence.
          </p>
        </div>

        <form onSubmit={handleAuthSubmit} className="lg:col-span-7 space-y-3">
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setAuthMode("register")}
              className={`inline-flex items-center gap-1 rounded-lg px-3 py-1 text-xs font-semibold border ${
                authMode === "register" ? "bg-slate-900 text-white border-slate-900" : "bg-white text-slate-600 border-slate-200"
              }`}
            >
              <UserPlus className="h-3.5 w-3.5" /> Register Account
            </button>
            <button
              type="button"
              onClick={() => setAuthMode("login")}
              className={`inline-flex items-center gap-1 rounded-lg px-3 py-1 text-xs font-semibold border ${
                authMode === "login" ? "bg-slate-900 text-white border-slate-900" : "bg-white text-slate-600 border-slate-200"
              }`}
            >
              <LogIn className="h-3.5 w-3.5" /> Sign In
            </button>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
            {authMode === "register" && (
              <input
                type="text"
                required
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Full name"
                className="rounded-xl border border-slate-200 px-3 py-2 text-xs"
              />
            )}
            <input
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="Email address"
              className="rounded-xl border border-slate-200 px-3 py-2 text-xs"
            />
            <input
              type="password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Password (min 4 chars)"
              className="rounded-xl border border-slate-200 px-3 py-2 text-xs"
            />
          </div>
          <button
            type="submit"
            disabled={authBusy}
            className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white px-4 py-2 text-xs font-semibold"
          >
            <KeyRound className="h-3.5 w-3.5" />
            {authBusy ? "Authenticating..." : authMode === "register" ? "Create Account & Sign In" : "Sign In"}
          </button>
        </form>
      </section>

      {/* Brand Logo & Watermark */}
      <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm grid grid-cols-1 lg:grid-cols-12 gap-6 items-center">
        <div className="lg:col-span-6 space-y-1.5">
          <div className="flex items-center gap-2 text-sm font-semibold text-slate-900">
            <Sparkles className="h-4 w-4 text-indigo-600" />
            Brand Logo &amp; Visual Watermark
          </div>
          <p className="text-xs text-slate-600">
            Every AI-generated image and MP4 video automatically displays your brand logo badge and watermark handle so your visuals build instant brand recognition.
          </p>
        </div>
        <form onSubmit={handleSaveWatermark} className="lg:col-span-6 flex flex-wrap items-center gap-2.5">
          {logoUrl && (
            <img src={logoUrl} alt="Brand Logo" className="h-9 w-9 rounded-lg object-cover border border-slate-200" />
          )}
          <input
            type="text"
            required
            maxLength={28}
            value={brandLabel}
            onChange={(e) => setBrandLabel(e.target.value)}
            placeholder="e.g., @vibeof_1420 or CREOVA"
            className="flex-1 min-w-[160px] rounded-xl border border-slate-200 px-3 py-2 text-xs"
          />
          <button
            type="submit"
            disabled={brandBusy}
            className="rounded-xl bg-slate-900 hover:bg-slate-800 text-white px-3.5 py-2 text-xs font-semibold"
          >
            Save Watermark
          </button>
          <label className="inline-flex items-center gap-1.5 cursor-pointer rounded-xl border border-slate-200 bg-slate-50 hover:bg-slate-100 px-3 py-2 text-xs font-medium text-slate-700">
            <FileUp className="h-3.5 w-3.5" />
            <span>Upload Logo</span>
            <input type="file" accept="image/*" onChange={handleUploadLogo} className="hidden" />
          </label>
        </form>
      </section>

      {/* Social Platform Connectors */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Instagram */}
        <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm space-y-4">
          <div className="flex items-center justify-between">
            <div>
              <h3 className="text-sm font-semibold text-slate-900">Instagram Business / Creator</h3>
              <p className="text-xs text-slate-500">Official Meta Graph API, Publora bridge, or Sandbox Demo mode</p>
            </div>
            <span
              className={`rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${
                connectors?.instagram?.connected
                  ? "bg-emerald-50 text-emerald-700 border-emerald-200"
                  : "bg-slate-100 text-slate-600 border-slate-200"
              }`}
            >
              {connectors?.instagram?.connected ? `Connected (${connectors.instagram.mode})` : "Disconnected"}
            </span>
          </div>

          {igAccount && igAccount.status === "connected" && (
            <div className="rounded-xl bg-slate-50 border border-slate-200 p-3 text-xs flex items-center justify-between">
              <div>
                <div className="font-semibold text-slate-800">{igAccount.account_handle || igAccount.account_name}</div>
                <div className="text-slate-500">
                  Mode: {igAccount.connection_mode} {igAccount.token_preview ? `· Token: ${igAccount.token_preview}` : ""}
                </div>
              </div>
              <button
                type="button"
                onClick={() => handleDisconnect("instagram")}
                className="inline-flex items-center gap-1 rounded-lg border border-rose-200 bg-white px-2.5 py-1 text-xs font-semibold text-rose-700"
              >
                <Unlink className="h-3.5 w-3.5" /> Disconnect
              </button>
            </div>
          )}

          <div className="space-y-3">
            <div className="flex flex-wrap gap-2">
              {(
                [
                  { id: "sandbox", label: "Sandbox / Demo Mode" },
                  { id: "official_api", label: "Official Meta Graph API" },
                  { id: "publora", label: "Publora Connector" },
                ] as const
              ).map((m) => (
                <button
                  key={m.id}
                  type="button"
                  onClick={() => setIgMode(m.id)}
                  className={`px-3 py-1.5 rounded-lg text-xs font-medium border ${
                    igMode === m.id ? "bg-slate-900 text-white border-slate-900" : "bg-white text-slate-600 border-slate-200"
                  }`}
                >
                  {m.label}
                </button>
              ))}
            </div>

            <input
              type="text"
              value={igHandle}
              onChange={(e) => setIgHandle(e.target.value)}
              placeholder="@instagram_handle"
              className="w-full rounded-xl border border-slate-200 px-3 py-2 text-xs"
            />
            {igMode === "official_api" && (
              <>
                <input
                  type="text"
                  value={igAccountId}
                  onChange={(e) => setIgAccountId(e.target.value)}
                  placeholder="IG Business Account ID (e.g., 178414...)"
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-xs"
                />
                <input
                  type="password"
                  value={igToken}
                  onChange={(e) => setIgToken(e.target.value)}
                  placeholder="Meta Graph OAuth Access Token (stored encrypted)"
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-xs"
                />
              </>
            )}
            {igMode === "sandbox" && (
              <p className="text-[11px] text-amber-700 bg-amber-50 border border-amber-200 rounded-xl p-2.5">
                Sandbox Demo Mode safely simulates publishing and records clear <code>sandbox_demo</code> logs without touching live Instagram accounts.
              </p>
            )}
            <button
              type="button"
              disabled={busyPlat === "instagram"}
              onClick={() => handleConnect("instagram")}
              className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white px-4 py-2 text-xs font-semibold"
            >
              <Link2 className="h-3.5 w-3.5" /> Save Instagram Connection
            </button>
          </div>
        </section>

        {/* LinkedIn */}
        <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm space-y-4">
          <div className="flex items-center justify-between">
            <div>
              <h3 className="text-sm font-semibold text-slate-900">LinkedIn Profile / Organization</h3>
              <p className="text-xs text-slate-500">Official LinkedIn API, Publora bridge, or Sandbox Demo mode</p>
            </div>
            <span
              className={`rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${
                connectors?.linkedin?.connected
                  ? "bg-emerald-50 text-emerald-700 border-emerald-200"
                  : "bg-slate-100 text-slate-600 border-slate-200"
              }`}
            >
              {connectors?.linkedin?.connected ? `Connected (${connectors.linkedin.mode})` : "Disconnected"}
            </span>
          </div>

          {liAccount && liAccount.status === "connected" && (
            <div className="rounded-xl bg-slate-50 border border-slate-200 p-3 text-xs flex items-center justify-between">
              <div className="flex items-center gap-2">
                <CheckCircle2 className="h-4 w-4 text-emerald-600" />
                <div>
                  <div className="font-semibold text-slate-800">{liAccount.account_name || liAccount.account_handle}</div>
                  <div className="text-slate-500">
                    Mode: {liAccount.connection_mode} {liAccount.token_preview ? `· Token: ${liAccount.token_preview}` : ""}
                  </div>
                </div>
              </div>
              <button
                type="button"
                onClick={() => handleDisconnect("linkedin")}
                className="inline-flex items-center gap-1 rounded-lg border border-rose-200 bg-white px-2.5 py-1 text-xs font-semibold text-rose-700"
              >
                <Unlink className="h-3.5 w-3.5" /> Disconnect
              </button>
            </div>
          )}

          <div className="space-y-3">
            <div className="flex flex-wrap gap-2">
              {(
                [
                  { id: "sandbox", label: "Sandbox / Demo Mode" },
                  { id: "official_api", label: "Official LinkedIn API" },
                  { id: "publora", label: "Publora Connector" },
                ] as const
              ).map((m) => (
                <button
                  key={m.id}
                  type="button"
                  onClick={() => setLiMode(m.id)}
                  className={`px-3 py-1.5 rounded-lg text-xs font-medium border ${
                    liMode === m.id ? "bg-slate-900 text-white border-slate-900" : "bg-white text-slate-600 border-slate-200"
                  }`}
                >
                  {m.label}
                </button>
              ))}
            </div>

            <input
              type="text"
              value={liHandle}
              onChange={(e) => setLiHandle(e.target.value)}
              placeholder="Profile / Page Name"
              className="w-full rounded-xl border border-slate-200 px-3 py-2 text-xs"
            />
            {liMode === "official_api" && (
              <>
                <input
                  type="text"
                  value={liUrn}
                  onChange={(e) => setLiUrn(e.target.value)}
                  placeholder="LinkedIn Person or Org URN (e.g., urn:li:person:...)"
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-xs"
                />
                <input
                  type="password"
                  value={liToken}
                  onChange={(e) => setLiToken(e.target.value)}
                  placeholder="LinkedIn OAuth 2.0 Access Token (stored encrypted)"
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-xs"
                />
              </>
            )}
            {liMode === "sandbox" && (
              <p className="text-[11px] text-amber-700 bg-amber-50 border border-amber-200 rounded-xl p-2.5">
                Sandbox Demo Mode simulates LinkedIn dispatches locally with clear <code>sandbox_demo</code> labeling.
              </p>
            )}
            <button
              type="button"
              disabled={busyPlat === "linkedin"}
              onClick={() => handleConnect("linkedin")}
              className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white px-4 py-2 text-xs font-semibold"
            >
              <Link2 className="h-3.5 w-3.5" /> Save LinkedIn Connection
            </button>
          </div>
        </section>
      </div>
    </div>
  );
}
