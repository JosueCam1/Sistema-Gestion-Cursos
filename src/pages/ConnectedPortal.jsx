import { PortalToasts } from "../components/ui/PortalToasts.jsx";
import { PortalLanguage } from "../services/portalLanguage.jsx";
import { useCallback, useEffect, useState } from "react";
import { AuthScreen } from "./AuthScreen.jsx";
import { portalApi } from "../services/portalApi.js";
import { apiRequest } from "../services/apiClient.js";
import App from "../App.jsx";

import { ConnectedShell } from "./ConnectedShell.jsx";

const admissionsRoles = {ADMIN: "administrador", COORDINADOR: "coordinador", TUTOR: "tutor", POSTULANTE: "postulante"};

function ConnectedExperience({ profile, ...session }) {
  const [workspace, setWorkspace] = useState(undefined);
  const [academicRoles, setAcademicRoles] = useState([]);
  const refreshWorkspace = useCallback(async () => {
    try { setWorkspace(await apiRequest("/admissions/workspace")); }
    catch (error) { if (error.status === 401) session.onSessionExpired(); }
  }, [session.onSessionExpired]);
  useEffect(() => {
    const controller = new AbortController();
    apiRequest("/admissions/workspace", {signal: controller.signal})
      .then(data => { if (!controller.signal.aborted) setWorkspace(data); })
      .catch(error => {
        if (controller.signal.aborted) return;
        if (error.status === 401) session.onSessionExpired();
        else setWorkspace(null);
      });
    const verifyAcademicAccess = () => apiRequest("/academic/access/me", {signal: controller.signal})
      .then(data => { if (!controller.signal.aborted) setAcademicRoles(data.roles); })
      .catch(() => {});
    verifyAcademicAccess();
    return () => controller.abort();
  }, [profile.id, session.onSessionExpired]);
  if (workspace === undefined) return <p role="status">Cargando el portal…</p>;
  const role = admissionsRoles[workspace?.role];
  return role ? <App connection={{...session, profile, role, workspace, refreshWorkspace,
    academicRoles}} /> : <ConnectedShell profile={profile} {...session} />;
}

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

  return <PortalLanguage locale={locale}><PortalToasts key={profile.id}><ConnectedExperience profile={profile} busy={busy} error={error}
    onLogout={logout} onProfileChange={setProfile} onSessionExpired={expireSession} /></PortalToasts></PortalLanguage>;
}
