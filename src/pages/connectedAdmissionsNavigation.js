import {
  Activity, Bell, BookOpen, CalendarDays, ClipboardList, FileBarChart2, GraduationCap,
  LayoutDashboard, Mail, MessageCircle, MessageSquare, Settings2, ShieldCheck,
  SlidersHorizontal, UploadCloud, Users,
} from "lucide-react";

export const admissionsMenus = {
  coordinador: [
    ["panel", "Panel", LayoutDashboard], ["programas", "Programas", GraduationCap],
    ["cursos", "Cursos", BookOpen], ["postulantes", "Postulantes", Users],
    ["seguimiento", "Seguimiento", MessageSquare], ["alertas", "Alertas", Bell],
    ["reportes", "Reportes", FileBarChart2], ["auditoria", "Auditoría", ShieldCheck],
    ["ajustes", "Ajustes", SlidersHorizontal],
  ],
  estudiante: [
    ["avance", "Mi avance", Activity], ["mis-cursos", "Mis cursos", BookOpen],
    ["evidencias", "Evidencias", UploadCloud], ["plazos", "Plazos", CalendarDays],
    ["avisos", "Avisos", Bell], ["mi-tutor", "Mi tutor", MessageCircle],
  ],
  profesor: [
    ["tutor-postulantes", "Postulantes", Users], ["tutor-seguimiento", "Seguimiento", ClipboardList],
    ["agenda", "Agenda", CalendarDays], ["tutor-alertas", "Alertas", Bell],
    ["plantillas", "Plantillas", Mail], ["tutor-reportes", "Reportes", FileBarChart2],
  ],
  administrador: [
    ["admin-resumen", "Resumen", LayoutDashboard], ["usuarios", "Usuarios", Users],
    ["configuracion", "Configuración", Settings2], ["admin-reportes", "Reportes", FileBarChart2],
  ],
};
