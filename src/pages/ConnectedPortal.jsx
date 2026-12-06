import { PortalToasts } from "../components/ui/PortalToasts.jsx";
import { PortalLanguage } from "../services/portalLanguage.jsx";
import { useCallback, useEffect, useState } from "react";
import { AuthScreen } from "./AuthScreen.jsx";
import { portalApi } from "../services/portalApi.js";

import { ConnectedShell } from "./ConnectedShell.jsx";

export function ConnectedPortal() {
  const [profile, setProfile] = useState(null);
  const [sessionReady, setSessionReady] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const locale = profile?.locale ?? "es";
  useEffect(() => {
    const previous = document.documentElement.lang;
    document.documentElement.lang = locale;
    return () => { document.documentElement.lang = previous; };
  }, [locale]);

  useEffect(() => {
    let active = true;
    portalApi.profile()
      .then((current) => { if (active) setProfile(current); })
      .catch((failure) => {
        if (active && failure.status !== 401) setError(failure.message);
      })
      .finally(() => { if (active) setSessionReady(true); });
    return () => { active = false; };
  }, []);

  const expireSession = useCallback(() => {
    setProfile(null);
    setError("La sesión expiró. Ingresa de nuevo.");
  }, []);

  async function login(event) {
    event.preventDefault();
    const credentials = Object.fromEntries(new FormData(event.currentTarget));
    setBusy(true);
    setError("");
    try {
      setProfile(await portalApi.login(credentials));
    } catch (failure) {
      setError(failure.message);
    } finally {
      setBusy(false);
    }
  }

  async function logout() {
    setBusy(true);
    setError("");
    try {
      await portalApi.logout();
      setProfile(null);
    } catch (failure) {
      setError(failure.message);
    } finally {
      setBusy(false);
    }
  }

  if (!sessionReady) return <p role="status">Comprobando sesión…</p>;

  if (!profile) return <AuthScreen connected onLogin={login} busy={busy} error={error} />;

  return <PortalLanguage locale={locale}><PortalToasts key={profile.id}><ConnectedShell profile={profile} busy={busy} error={error}
    onLogout={logout} onProfileChange={setProfile} onSessionExpired={expireSession} /></PortalToasts></PortalLanguage>;
}
