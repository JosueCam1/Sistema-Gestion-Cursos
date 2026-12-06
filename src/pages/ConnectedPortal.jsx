import { useCallback, useEffect, useState } from "react";
import { GraduationCap } from "lucide-react";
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

  if (!profile) {
    return (
      <main className="auth-shell">
        <section className="auth-visual">
          <div className="brand-lockup">
            <span className="brand-mark"><GraduationCap size={21} /></span>
            <span className="brand-name">impulso<span>posgrados</span></span>
          </div>
          <div className="auth-visual-content"><h1>Portal académico</h1></div>
        </section>
        <section className="auth-form-side">
          <div className="auth-form-card">
            <h2>Inicia sesión</h2>
            <form className="auth-form" onSubmit={login}>
              <label className="field">
                <span>Correo institucional</span>
                <input name="email" type="email" autoComplete="username" maxLength={254} required />
              </label>
              <label className="field">
                <span>Contraseña</span>
                <input name="password" type="password" autoComplete="current-password" maxLength={256} required />
              </label>
              {error && <p role="alert">{error}</p>}
              <button className="button button-primary" disabled={busy} type="submit">
                {busy ? "Ingresando…" : "Ingresar"}
              </button>
            </form>
          </div>
        </section>
      </main>
    );
  }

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
