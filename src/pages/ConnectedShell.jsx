import { usePortalLanguage } from "../services/portalLanguage.jsx";
import { useEffect, useState } from "react";
import {
  Bell, BookOpen, CalendarDays, ClipboardList, GraduationCap,
  LayoutDashboard, LogOut, Menu, MessageCircle, Search, Send, Users,
} from "lucide-react";
import { GlobalSearchDialog } from "../components/floating/GlobalSearchDialog.jsx";
import { ConnectedProfile, ProfileAvatar } from "./ConnectedProfile.jsx";
import { cx } from "../components/ui.jsx";
import { Screen, Section, SidePanel } from "../components/board/BoardPrimitives.jsx";
import { ConnectedOverview } from "./ConnectedOverview.jsx";
import { AcademicWorkspace } from "./AcademicWorkspace.jsx";
import { ConnectedPrograms } from "./coordinator/ConnectedPrograms.jsx";
import { WhatsAppPilot } from "./WhatsAppPilot.jsx";

const channelsEnabled = import.meta.env.VITE_WHATSAPP_PILOT === "true";
const links = {
  administrador: [
    ["inicio", "Resumen", LayoutDashboard], ["programas", "Programas", GraduationCap],
    ["cursos", "Cursos", BookOpen], ["personas", "Estudiantes", Users],
    ["cuentas", "Usuarios", Users], ["calendario", "Calendario", CalendarDays],
    ["tareas", "Asignaciones", ClipboardList], ["avisos", "Notificaciones", Bell],
    ["envio", "Enviar avisos", Send], ["canales", "Canales", MessageCircle],
  ],
  profesor: [
    ["inicio", "Panel docente", LayoutDashboard], ["cursos", "Mis cursos", BookOpen],
    ["personas", "Estudiantes", Users], ["calendario", "Agenda", CalendarDays],
    ["tareas", "Asignaciones", ClipboardList], ["avisos", "Notificaciones", Bell],
    ["envio", "Enviar avisos", Send],
  ],
  estudiante: [
    ["inicio", "Mi avance", LayoutDashboard], ["cursos", "Mis cursos", BookOpen],
    ["tareas", "Mis entregas", ClipboardList], ["calendario", "Plazos", CalendarDays],
    ["avisos", "Avisos", Bell], ["canales", "WhatsApp", MessageCircle],
  ],
};
const titles = {
  administrador: "Administrador",
  profesor: "Profesor",
  estudiante: "Estudiante",
};
const intro = {
  administrador: "Coordina programas, administra cuentas y organiza los cursos y paralelos.",
  profesor: "Organiza tus clases, publica actividades y acompaña a tus estudiantes.",
  estudiante: "Consulta tus cursos, revisa los plazos y entrega las actividades de tus paralelos.",
};
const subtitles = {
  programas: "Consulta y administra el catálogo de programas.",
  cursos: "Consulta contenidos, materiales y actividades por curso y paralelo.",
  personas: "Consulta los integrantes de los paralelos a los que tienes acceso.",
  cuentas: "Crea y administra cuentas con los roles autorizados.",
  calendario: "Revisa las clases y actividades con fecha programada.",
  tareas: "Revisa las actividades y sus entregas por curso.",
  avisos: "Consulta los avisos registrados en el portal.",
  envio: "Publica avisos para tus paralelos o estudiantes.",
  canales: "Consulta las opciones de comunicación disponibles para tu rol.",
  perfil: "Consulta los datos de tu cuenta institucional.",
};

export function ConnectedShell({ profile, busy, error, onLogout, onProfileChange, onSessionExpired }) {
  const { locale, t } = usePortalLanguage();
  const available = Object.keys(links).filter((role) => profile.roles.includes(role));
  const [page, setPage] = useState("inicio");
  const [mobileNav, setMobileNav] = useState(false);
  const [searchOpen, setSearchOpen] = useState(false);
  // The API uses administrator > teacher > student when a user has multiple roles.
  const role = available[0];
  const menu = (links[role] ?? []).filter(([id]) => id !== "canales" || role === "estudiante" || channelsEnabled);
  const allowedPage = menu.some(([id]) => id === page) || page === "perfil" ? page : "inicio";
  const title = t(menu.find(([id]) => id === allowedPage)?.[1] ?? "Mi perfil");
  const initials = profile.name.trim().split(/\s+/).slice(0, 2).map((word) => word[0]).join("").toUpperCase();
  const canManage = role === "administrador";

  useEffect(() => {
    function shortcut(event) {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        if (role) setSearchOpen(true);
      }
      if (event.key === "Escape") setMobileNav(false);
    }
    window.addEventListener("keydown", shortcut);
    return () => window.removeEventListener("keydown", shortcut);
  }, [role]);

  function navigate(next) {
    setPage(next);
    setMobileNav(false);
    setSearchOpen(false);
  }

  if (!role) return <main className="connected-portal">
    <h1>{t("Portal académico")}</h1><p>{t("Tu cuenta no tiene un rol asignado para este portal.")}</p>
    <button className="button button-light" type="button" onClick={onLogout}>{t("Cerrar sesión")}</button>
  </main>;

  return <div className="app-shell reference-board-view connected-board">
    <a className="skip-link" href="#main-content">{t("Saltar al contenido")}</a>
    <aside id="portal-navigation" className={cx("sidebar", mobileNav && "sidebar-open")}>
      <div className="brand-lockup"><span className="brand-mark" aria-label={t("Portal de maestrías")}>PM</span></div>
      <div className="sidebar-context"><span className="context-dot" /> {t("PORTAL ACADÉMICO")}</div>
      <button type="button" className="reference-user-mark reference-user-profile-button"
        aria-label={t("Abre el perfil de") + " " + profile.name} onClick={() => navigate("perfil")}><ProfileAvatar profile={profile} initials={initials} /></button>
      <nav aria-label={t("Navegación principal")} className="side-nav">
        {menu.map(([id, label, Icon]) => <button key={id} type="button"
          className={cx("nav-link", allowedPage === id && "active")}
          aria-current={allowedPage === id ? "page" : undefined} title={t(label)}
          onClick={() => navigate(id)}>
          <span className="nav-icon"><Icon size={18} strokeWidth={1.9} /></span>
          <span className="nav-label">{t(label)}</span>
        </button>)}
      </nav>
      <div className="sidebar-bottom"><div className="side-user">
        <ProfileAvatar profile={profile} initials={initials} />
        <div><strong>{profile.name}</strong><span>{t(titles[role])}</span></div>
        <button type="button" className="icon-button subtle" aria-label={t("Cerrar sesión")}
          disabled={busy} onClick={onLogout}><LogOut size={16} /></button>
      </div></div>
    </aside>
    {mobileNav && <button type="button" className="sidebar-backdrop" aria-label={t("Cerrar menú")}
      onClick={() => setMobileNav(false)} />}
    <div className="workspace">
      <header className="topbar">
        <button type="button" className="mobile-menu icon-button" aria-label={t("Abrir menú")} aria-controls="portal-navigation" aria-expanded={mobileNav}
          onClick={() => setMobileNav(true)}><Menu size={20} /></button>
        <div className="top-actions">
          <button type="button" className="global-search" onClick={() => setSearchOpen(true)}>
            <Search size={16} /><span>{t("Buscar secciones del portal")}</span><kbd>Ctrl K</kbd>
          </button>
          <button type="button" className="icon-button" aria-label={t("Ver avisos")}
            onClick={() => navigate("avisos")}><Bell size={18} /></button>
          <span className="reference-convocation">{t(titles[role])}</span>
        </div>
      </header>
      <main id="main-content" className="main-content" tabIndex={-1}>
        {error && <p role="alert">{error}</p>}
        <Screen title={title} subtitle={t(allowedPage === "inicio" ? intro[role] : subtitles[allowedPage])}
          aside={<SidePanel title={t("Mi cuenta")} subtitle={t(titles[role])}>
            <div className="connected-board-pad"><strong>{profile.name}</strong>
              <p>{profile.email}</p>
              <button className="button button-light" type="button" onClick={() => navigate("perfil")}>{t("Ver perfil")}</button>
            </div>
          </SidePanel>}>
          {allowedPage === "inicio" ? <ConnectedOverview key={role} role={role}
            onNavigate={navigate} onSessionExpired={onSessionExpired} /> :
          allowedPage === "perfil" ? <ConnectedProfile key={profile.id} profile={profile} initials={initials}
            roles={available.map((key) => t(titles[key]))} onProfileChange={onProfileChange}
            onSessionExpired={onSessionExpired} /> :
          allowedPage === "programas" ? <div className="connected-board-pad"><ConnectedPrograms onSessionExpired={onSessionExpired} /></div> :
          allowedPage === "canales" ? <div className="connected-board-pad"><WhatsAppPilot staff={canManage} onSessionExpired={onSessionExpired} /></div> :
          <div className="connected-board-pad"><AcademicWorkspace key={role}
            profile={{ ...profile, roles: [role] }} activePage={allowedPage}
            onSessionExpired={onSessionExpired} /></div>}
        </Screen>
      </main>
    </div>
    <GlobalSearchDialog connected open={searchOpen} onClose={() => setSearchOpen(false)} onNavigate={navigate}
      items={[...menu, ["perfil", "Mi perfil"]].map(([route, label]) => ({ route, title: t(label), detail: t(subtitles[route] ?? intro[role]), kind: "Secciones" }))} />
  </div>;
}
