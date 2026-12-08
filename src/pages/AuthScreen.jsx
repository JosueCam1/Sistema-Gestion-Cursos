
import { useState } from "react";
import "./AuthScreen.css";
import {
  ArrowRight,
  CheckCircle2,
  GraduationCap,
  Info,
  Eye,
  EyeOff,
  LockKeyhole,
  Mail,
  ShieldCheck,
} from "lucide-react";

export function AuthScreen({ onLogin, notify }) {
  const [view, setView] = useState("login");
  const [demoRole, setDemoRole] = useState("coordinador");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [passwordError, setPasswordError] = useState("");

  function submit(e) {
    e.preventDefault();

    if (view === "recover") {
      notify("Si el correo está registrado, recibirá instrucciones.");
      setView("login");
      return;
    }

    if (!email.toLowerCase().endsWith("@uide.edu.ec")) {
      notify("Ingresa un correo institucional @uide.edu.ec.");
      return;
    }

    if (!password.trim()) {
      notify("Ingresa tu contraseña.");
      return;
    }
    if (!/^[a-zA-Z0-9]{1,8}$/.test(password)) {
      notify("La contraseña debe tener máximo 8 caracteres y solo letras o números.");
      return;
    }

    // Acceso simulado exclusivamente para el frontend.
    onLogin(demoRole);
  }

  return (
    <main className="auth-shell">
      <section className="auth-visual">
        <div className="brand-lockup">
          <span className="brand-name">
            UNI <span>| MAESTRÍAS</span>
          </span>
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


          <h2>
            {view === "login"
              ? "Inicia sesión"
              : "Recupera tu acceso"}
          </h2>

          <p>
            {view === "login"
              ? "Ingresa con tus credenciales institucionales para continuar."
              : "Ingresa tu correo institucional para solicitar instrucciones de recuperación."}
          </p>

          <form onSubmit={submit} className="auth-form">
            <label className="field">
              <span>Usuario</span>

              <div className="auth-input-icon">
                <Mail size={17} />

                <input
                  required
                  type="email"
                  autoComplete="email"
                  placeholder="nombre@uide.edu.ec"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                />
              </div>
            </label>

            {view === "login" && (
              <label className="field">
                <span>Contraseña</span>

                <div className="auth-input-icon">
                  <LockKeyhole size={17} />

                  <input
                    required
                    type={showPassword ? "text" : "password"}
                    autoComplete="current-password"
                    placeholder="Máximo 8 caracteres"
                    maxLength={20}
                    value={password}
                    onChange={(e) => {
                      const value = e.target.value;

                      if (/[^a-zA-Z0-9]/.test(value)) {
                        setPasswordError("Solo se permiten letras y números.");
                        return;
                      }

                      if (value.length > 8) {
                        setPasswordError("La contraseña permite máximo 8 caracteres.");
                        return;
                      }

                      setPasswordError("");
                      setPassword(value);
                    }}
                  />
                
                  <button
                    type="button"
                    className="password-toggle"
                    onClick={() => setShowPassword(!showPassword)}
                    aria-label={
                      showPassword
                        ? "Ocultar contraseña"
                        : "Mostrar contraseña"
                    }
                  >
                    {showPassword ? (
                      <EyeOff size={17} />
                    ) : (
                      <Eye size={17} />
                    )}
                  </button>
                </div>
                {passwordError && (
                  <small className="password-error">
                    {passwordError}
                  </small>
                )}
                
              </label>
            )}

            {view === "login" && (
              <button
                className="auth-forgot"
                type="button"
                onClick={() => setView("recover")}
              >
                ¿Olvidaste tu contraseña?
              </button>
            )}

            <button
              className="button button-primary button-full auth-submit"
              type="submit"
            >
              {view === "login"
                ? "Iniciar sesión"
                : "Enviar instrucciones"}

              <ArrowRight size={16} />
            </button>
          </form>


          {view === "recover" && (
            <div className="auth-switch">
              ¿Ya tienes acceso?{" "}
              <button type="button" onClick={() => setView("login")}>
                Volver al inicio de sesión
              </button>
            </div>
          )}
        </div>

        <footer className="auth-footer">
          © 2026. Desarrollado por estudiantes.        
        </footer>
      </section>
    </main>
  );
}
