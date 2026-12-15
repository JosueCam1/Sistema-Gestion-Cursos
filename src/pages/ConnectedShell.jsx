import { SearchTrigger } from "../components/ui/Search.jsx";
import { usePortalLanguage } from "../services/portalLanguage.jsx";
import { useEffect, useRef, useState } from "react";
import {
  Bell, BookOpen, CalendarDays, ClipboardList, GraduationCap,
  LayoutDashboard, LogOut, Menu, MessageCircle, Search, Send, Users,
} from "lucide-react";
import { GlobalSearchDialog } from "../components/floating/GlobalSearchDialog.jsx";
import { ConnectedProfile, ProfileAvatar } from "./ConnectedProfile.jsx";
import { cx } from "../components/ui.jsx";
import { Screen, Section, SidePanel } from "../components/board/BoardPrimitives.jsx";
import { StudentHome } from "./StudentHome.jsx";
import { ConnectedOverview } from "./ConnectedOverview.jsx";
import { AcademicWorkspace } from "./AcademicWorkspace.jsx";
import { ConnectedPrograms } from "./coordinator/ConnectedPrograms.jsx";
import { WhatsAppPilot } from "./WhatsAppPilot.jsx";
import { NativeAdmissions } from "./NativeAdmissions.jsx";
import { apiRequest } from "../services/apiClient.js";
import { NoraShortcut } from "../components/ui/NoraShortcut.jsx";
import { PortalLoading } from "../components/ui/PortalLoading.jsx";
import { whatsappPilotRequest } from "../services/whatsappPilotApi.js";
import { admissionsMenus } from "./connectedAdmissionsNavigation.js";

const channelsEnabled = import.meta.env.VITE_WHATSAPP_PILOT === "true";
const links = {
  administrador: [
    ["inicio", "Resumen", LayoutDashboard], ["programas", "Programas", GraduationCap],
    ["cursos", "Cursos", BookOpen], ["personas", "Estudiantes", Users],
    ["cuentas", "Usuarios", Users], ["calendario", "Calendario", CalendarDays],
    ["tareas", "Asignaciones", ClipboardList], ["avisos", "Notificaciones", Bell],
    ["envio", "Enviar avisos", Send], ["canales", "Canales", MessageCircle],
  ],
  coordinador: [["admisiones", "Admisiones", GraduationCap]],
  profesor: [
    ["inicio", "Panel docente", LayoutDashboard], ["cursos", "Mis cursos", BookOpen],
    ["personas", "Estudiantes", Users], ["calendario", "Agenda", CalendarDays],
    ["tareas", "Asignaciones", ClipboardList], ["avisos", "Notificaciones", Bell],
    ["envio", "Enviar avisos", Send],
  ],
  estudiante: [
    ["inicio", "Inicio", LayoutDashboard], ["cursos", "Mis cursos", BookOpen],
    ["tareas", "Mis entregas", ClipboardList], ["calendario", "Plazos", CalendarDays],
    ["avisos", "Avisos", Bell], ["canales", "WhatsApp", MessageCircle],
  ],
};
const titles = {
  administrador: "Administrador",
  coordinador: "Coordinador",
  profesor: "Profesor",
  estudiante: "Estudiante",
};
const intro = {
  administrador: "Coordina programas, administra cuentas y organiza los cursos y paralelos.",
  coordinador: "Gestiona las convocatorias y el seguimiento de postulantes.",
  profesor: "Organiza tus clases, publica actividades y acompaña a tus estudiantes.",
  estudiante: "Consulta tus cursos, revisa los plazos y entrega las actividades de tus paralelos.",
};
const subtitles = {
  admisiones: "Consulta y gestiona el proceso de admisión según tu rol.",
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
  const [courseEntry, setCourseEntry] = useState(null);
  const [mobileNav, setMobileNav] = useState(false);
  const [searchOpen, setSearchOpen] = useState(false);
  const [noraContext, setNoraContext] = useState(null);
  const [noraChat, setNoraChat] = useState(null);
  const [nativeEnabled, setNativeEnabled] = useState(null);
  const [academicRoles, setAcademicRoles] = useState(null);
  const menuTrigger = useRef(null);
  const navRef = useRef(null);
  const mainHeading = useRef(null);
  // The same identity can teach a group and tutor individual applicants.
  const role = academicRoles?.[0] ?? available[0];
  const hasAcademic = academicRoles?.includes(role) ?? false;
  const academicMenu = (links[role] ?? []).filter(([id]) => id !== "canales" || role === "estudiante" || channelsEnabled);
  const menu = nativeEnabled ? [...(admissionsMenus[role] ?? [])] : hasAcademic ? [...academicMenu] :
    role === "coordinador" ? links.coordinador : [];
  if (nativeEnabled && role === "estudiante" && channelsEnabled) {
    menu.push(["canales", "NORA", MessageCircle]);
  }
  const defaultPage = nativeEnabled ? menu[0]?.[0] : hasAcademic || nativeEnabled === null ? "inicio" : "admisiones";
  const allowedPage = menu.some(([id]) => id === page) || page === "perfil" ? page : defaultPage;
  const title = t(menu.find(([id]) => id === allowedPage)?.[1] ?? (allowedPage === "inicio" ? "Resumen" : "Mi perfil"));
  const studentHome = hasAcademic && role === "estudiante" && allowedPage === "inicio";
  const roleLabel = nativeEnabled ? ({ estudiante: "Postulante", profesor: "Tutor" }[role] ?? titles[role]) : titles[role];
  const initials = profile.name.trim().split(/\s+/).slice(0, 2).map((word) => word[0]).join("").toUpperCase();
  const canManage = role === "administrador";

  useEffect(() => {
    const controller = new AbortController();
    const read = (path) => apiRequest(path, { signal: controller.signal });
    Promise.allSettled([read("/admissions/availability"), read("/academic/access/me")])
      .then(([native, academic]) => {
        if (controller.signal.aborted) return;
        const enabled = native.status === "fulfilled" && native.value.enabled;
        setNativeEnabled(enabled);
        setAcademicRoles(academic.status === "fulfilled" ? academic.value.roles :
          (!enabled && academic.reason?.status === 404 ? profile.roles : []));
      });
    return () => controller.abort();
  }, [profile.id, profile.roles]);

  useEffect(() => {
    if (role !== "estudiante" || allowedPage === "canales") return;
    let current = true;
    whatsappPilotRequest("/me/chat").then(({ url }) => {
      if (current) setNoraChat(url);
    }).catch(() => { if (current) setNoraChat(null); });
    return () => { current = false; };
  }, [role, allowedPage, profile.id]);

  useEffect(() => {
    if (mobileNav) (navRef.current?.querySelector('[aria-current="page"]') ?? navRef.current?.querySelector(".nav-link"))?.focus();
  }, [mobileNav]);

  function closeMobileNav() {
    setMobileNav(false);
    menuTrigger.current?.focus();
  }

  useEffect(() => {
    function shortcut(event) {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        if (role) setSearchOpen(true);
      }
      if (event.key === "Escape" && mobileNav) closeMobileNav();
    }
    window.addEventListener("keydown", shortcut);
    return () => window.removeEventListener("keydown", shortcut);
  }, [role, mobileNav]);

  function navigate(next, context = null) {
    setNoraContext(next === "canales" ? context : null);
    setCourseEntry(next === "cursos" ? context : null);
    setPage(next);
    setMobileNav(false);
    setSearchOpen(false);
    if (mobileNav) mainHeading.current?.focus();
  }

  function openNora(item) {
    navigate("canales", item?.id ?? null);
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
      <nav aria-label={t("Navegación principal")} className="side-nav" ref={navRef}>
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
        <div><strong>{profile.name}</strong><span>{t(roleLabel)}</span></div>
        <button type="button" className="icon-button subtle" aria-label={t("Cerrar sesión")}
          disabled={busy} onClick={onLogout}><LogOut size={16} /></button>
      </div></div>
    </aside>
    {mobileNav && <button type="button" className="sidebar-backdrop" aria-label={t("Cerrar menú")}
      onClick={closeMobileNav} />}
    <div className="workspace">
      <header className="topbar">
        <button type="button" className="mobile-menu icon-button" aria-label={t("Abrir menú")} aria-controls="portal-navigation" aria-expanded={mobileNav} ref={menuTrigger}
          onClick={() => setMobileNav(true)}><Menu size={20} /></button>
        <div className="top-actions">
          <SearchTrigger label={t("Buscar secciones del portal")} onClick={() => setSearchOpen(true)} />
          <button type="button" className="icon-button" aria-label={t("Ver avisos")}
            onClick={() => navigate(nativeEnabled ? ({estudiante: "avisos", profesor: "tutor-alertas",
              coordinador: "alertas", administrador: "admin-resumen"}[role]) : hasAcademic ? "avisos" : "admisiones")}><Bell size={18} /></button>
          <span className="reference-convocation">{t(roleLabel)}</span>
        </div>
      </header>
      <main id="main-content" className={cx("main-content", allowedPage === "panel" && "reference-dashboard")} tabIndex={-1} ref={mainHeading}>
        {error && <p role="alert">{error}</p>}
        {nativeEnabled && allowedPage !== "canales" && allowedPage !== "perfil" ?
          <NativeAdmissions route={allowedPage} onNavigate={navigate} onSessionExpired={onSessionExpired} /> :
        <Screen title={studentHome ? `${t("Hola")}, ${profile.name}!` : title}
          subtitle={studentHome ? t("Tu espacio académico") : t(allowedPage === "inicio" ? intro[role] : subtitles[allowedPage])}
          className={studentHome ? "student-home-screen" : allowedPage === "cursos" ? "course-screen" : ""}
          aside={!studentHome && allowedPage !== "cursos" && <SidePanel title={t("Mi cuenta")} subtitle={t(roleLabel)}>
            <div className="connected-board-pad connected-account">
              <div className="connected-account-identity"><ProfileAvatar profile={profile} initials={initials} />
                <div><strong>{profile.name}</strong><p>{profile.email}</p></div></div>
              <button className="button button-light" type="button" onClick={() => navigate("perfil")}>{t("Ver perfil")}</button>
              {role === "estudiante" && (hasAcademic || channelsEnabled) && <NoraShortcut chatUrl={noraChat} onOpen={openNora} />}
            </div>
          </SidePanel>}>
          {nativeEnabled === null && allowedPage === "inicio" ? <PortalLoading metrics /> :
          studentHome ? <StudentHome key={profile.id} profile={profile} onNavigate={navigate} onSessionExpired={onSessionExpired} /> :
          allowedPage === "inicio" ? <ConnectedOverview key={role} role={role} showSourceProgress={!nativeEnabled}
            onNavigate={navigate} onSessionExpired={onSessionExpired} /> :
          allowedPage === "perfil" ? <ConnectedProfile key={profile.id} profile={profile} initials={initials}
            roles={available.map((key) => t(titles[key]))} onProfileChange={onProfileChange}
            onSessionExpired={onSessionExpired} /> :
          allowedPage === "programas" ? <div className="connected-board-pad"><ConnectedPrograms onSessionExpired={onSessionExpired} /></div> :
          allowedPage === "admisiones" ? <div className="connected-board-pad"><NativeAdmissions onSessionExpired={onSessionExpired} /></div> :
          allowedPage === "canales" ? <div className="connected-board-pad"><WhatsAppPilot staff={canManage} nativeAdmission={nativeEnabled} contextItemId={noraContext} onSessionExpired={onSessionExpired} onNavigate={navigate} /></div> :
          <div className="connected-board-pad"><AcademicWorkspace key={courseEntry ? `${role}-course-${courseEntry.section_id}-${courseEntry.id ?? courseEntry.panel}` : role}
            courseEntry={courseEntry}
            profile={{ ...profile, roles: [role], native_admissions: nativeEnabled }} activePage={allowedPage}
            noraChat={noraChat} onOpenNora={openNora}
            onSessionExpired={onSessionExpired} /></div>}
        </Screen>}
      </main>
    </div>
    <GlobalSearchDialog connected open={searchOpen} onClose={() => setSearchOpen(false)} onNavigate={navigate}
      items={[...menu, ["perfil", "Mi perfil"]].map(([route, label]) => ({ route, title: t(label), detail: t(subtitles[route] ?? intro[role]), kind: "Secciones" }))} />
  </div>;
}
