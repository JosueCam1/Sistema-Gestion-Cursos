import { useCallback, useEffect, useState } from "react";
import { AuthScreen } from "./AuthScreen.jsx";
import { portalApi } from "../services/portalApi.js";
import { WhatsAppPilot } from "./WhatsAppPilot.jsx";
import { AcademicWorkspace } from "./AcademicWorkspace.jsx";
import { ConnectedPrograms } from "./coordinator/ConnectedPrograms.jsx";

const roleLabels = {
  administrador: "Administrador",
  profesor: "Profesor",
  estudiante: "Estudiante",
};

export function ConnectedPortal() {
  const [profile, setProfile] = useState(null);
  const [sessionReady, setSessionReady] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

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

  const canManagePrograms = profile.roles.includes("administrador");
  return (
    <main className="connected-portal">
      <header className="connected-header">
        <div>
          <h1>Portal académico</h1>
          <p>{profile.name} · {profile.roles.map((role) => roleLabels[role] ?? role).join(", ")}</p>
        </div>
        <button className="button button-light" type="button" disabled={busy} onClick={logout}>Cerrar sesión</button>
      </header>
      {error && <p role="alert">{error}</p>}
      <AcademicWorkspace profile={profile} onSessionExpired={expireSession} />
      {canManagePrograms && <details><summary>Catálogo de programas</summary>
        <ConnectedPrograms onSessionExpired={expireSession} />
      </details>}
      {import.meta.env.VITE_WHATSAPP_PILOT === "true" &&
        (canManagePrograms || profile.roles.includes("estudiante")) && <WhatsAppPilot staff={canManagePrograms} />}
    </main>
  );
}
