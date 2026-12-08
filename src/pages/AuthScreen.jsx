import { LabelInput } from "../components/ui/LabelInput.jsx";
import "./AuthScreen.css";
import { useState } from "react";
import { ArrowRight, CheckCircle2, Info, Mail, LockKeyhole, Eye, EyeOff } from "lucide-react";

export function AuthScreen({ onLogin, notify, connected = false, busy = false, error = "" }) {
  const [view, setView] = useState("login");
  const [showPassword, setShowPassword] = useState(false);
  const [demoRole, setDemoRole] = useState("coordinador");
  function submit(e) {
    e.preventDefault();
    if (connected) { if (!busy) onLogin(e); return; }
    if (view === "recover") {
      notify("Si el correo está registrado, recibirá instrucciones.");
      setView("login");
    } else {
      onLogin(demoRole);
    }
  }
  return (
    <main className="auth-shell melany-auth">
      <section className="auth-visual">
        <div className="brand-lockup">
          <span className="brand-name">UNI <span>| MAESTRÍAS</span></span>
        </div>
        <div className="auth-visual-content">
          <span className="eyebrow">PORTAL ACADÉMICO</span>
          <h1>
            Tu siguiente paso
            <br />
            empieza aquí.
          </h1>
          <p>
            Un espacio para acompañar tu proceso de formación y crecimiento
            profesional.
          </p>
          <div className="auth-benefits">
            <span>
              <CheckCircle2 size={16} /> Sigue tu avance académico
            </span>
            <span>
              <CheckCircle2 size={16} /> Coordina con tu tutor
            </span>
            <span>
              <CheckCircle2 size={16} /> Mantén tus entregas al día
            </span>
          </div>
        </div>
        <span className="auth-decoration auth-decoration-one" />
        <span className="auth-decoration auth-decoration-two" />
        <small className="auth-visual-footer">
          Impulso · Formación de posgrado
        </small>
      </section>
      <section className="auth-form-side">
        <div className="auth-form-card">
          <div className="auth-mobile-brand">
            UNI <span>| MAESTRÍAS</span>
          </div>
          <span className="eyebrow">BIENVENIDO/A</span>
          <h2>
            {view === "login"
              ? "Inicia sesión"
              : view === "recover"
                ? "Recupera tu acceso"
                : "Crea tu cuenta"}
          </h2>
          <p>
            {view === "login"
              ? "Ingresa con tu correo institucional para continuar."
              : view === "recover"
                ? connected ? "Te indicamos cómo volver a entrar al portal."
                            : "Te enviaremos instrucciones al correo asociado a tu cuenta."
                : "Regístrate para iniciar tu proceso de postulación."}
          </p>
          {connected && view === "recover" ? (
            <div className="auth-form">
              <p>La recuperación automática aún no está habilitada. Pide a coordinación que restablezca tu acceso.</p>
              <button type="button" className="button button-light button-full"
                onClick={() => setView("login")}>Volver al inicio de sesión</button>
            </div>
          ) : <form onSubmit={submit} className="auth-form">
            {view === "register" && (
              <LabelInput className="field">
                <span>Nombre completo</span>
                <input
                  required
                  autoComplete="name"
                  placeholder="Nombre y apellido"
                />
              </LabelInput>
            )}
            <LabelInput className="field">
              <span>Correo electrónico</span>
              <div className="auth-input-icon"><Mail size={17} aria-hidden="true" />
              <input
                required
                type="email"
                name="email"
                maxLength={254}
                autoComplete={connected ? "username" : "email"}
                placeholder="nombre@institucion.edu.ec"
              /></div>
            </LabelInput>
            {view !== "recover" && (
              <LabelInput className="field">
                <span>Contraseña</span>
                <div className="auth-input-icon"><LockKeyhole size={17} aria-hidden="true" />
                <input
                  required
                  type={showPassword ? "text" : "password"}
                  name="password"
                  maxLength={256}
                  autoComplete={
                    view === "login" ? "current-password" : "new-password"
                  }
                  placeholder="Ingresa tu contraseña"
                  minLength={connected ? undefined : 8}
                />
                <button type="button" className="password-toggle"
                  onClick={() => setShowPassword(value => !value)}
                  aria-label={showPassword ? "Ocultar contraseña" : "Mostrar contraseña"}>
                  {showPassword ? <EyeOff size={17} aria-hidden="true" /> : <Eye size={17} aria-hidden="true" />}
                </button></div>
              </LabelInput>
            )}
            {view === "login" && (
              <button
                className="auth-forgot"
                type="button"
                onClick={() => { setShowPassword(false); setView("recover"); }}
              >
                ¿Olvidaste tu contraseña?
              </button>
            )}
            {connected && error && <p role="alert">{error}</p>}
            <button
              disabled={connected && busy}
              className="button button-primary button-full auth-submit"
              type="submit"
            >
              {connected && busy ? "Ingresando…" : view === "login"
                ? "Iniciar sesión"
                : view === "recover"
                  ? "Enviar instrucciones"
                  : "Crear cuenta"}{" "}
              <ArrowRight size={16} />
            </button>
          </form>}
          {connected ? <p className="auth-demo-note"><Info size={14} /> Usa la cuenta que te asignó coordinación.</p> : <>
          <div className="auth-switch">
            {view === "login" ? (
              <>
                ¿Aún no tienes cuenta?{" "}
                <button onClick={() => setView("register")} type="button">
                  Regístrate
                </button>
              </>
            ) : (
              <>
                ¿Ya tienes una cuenta?{" "}
                <button onClick={() => setView("login")} type="button">
                  Inicia sesión
                </button>
              </>
            )}
          </div>
          <p className="auth-demo-note">
            <Info size={14} /> Acceso visual de demostración. La autenticación
            se conectará a FastAPI.
          </p>
          {view === "login" && (
            <div className="auth-demo-access">
              <LabelInput className="field">
                <span>Entrar directamente como</span>
                <select value={demoRole} onChange={(event) => setDemoRole(event.target.value)}>
                  <option value="coordinador">Coordinador</option>
                  <option value="tutor">Tutor</option>
                  <option value="postulante">Postulante</option>
                  <option value="administrador">Administrador</option>
                </select>
              </LabelInput>
              <button className="button button-light button-full" type="button" onClick={() => onLogin(demoRole)}>
                Acceder a la demostración
              </button>
              <small>Acceso local de prueba; no requiere una cuenta real.</small>
            </div>
          )}
          </>}
        </div>
        <footer className="auth-footer">
          © 2026 Impulso · Ayuda y privacidad
        </footer>
      </section>
    </main>
  );
}
