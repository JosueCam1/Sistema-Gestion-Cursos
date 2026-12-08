import { usePortalLanguage } from "../../services/portalLanguage.jsx";
import { useEffect, useMemo, useRef, useState } from "react";
import { Search } from "../ui/Search.jsx";
import { ArrowRight, X } from "lucide-react";
import { ActionDialogSkeleton } from "./ActionDialogSkeleton.jsx";

const normalize = (value) => value.trim().toLowerCase().normalize("NFD").replace(/\p{M}/gu, "");
const demoCategories = ["Todo", "Postulantes", "Programas", "Tutores"];

export function GlobalSearchDialog({ open, items, onClose, onNavigate, connected = false }) {
  const { locale, t } = usePortalLanguage();
  const ref = useRef(null);
  const categories = connected ? ["Todo", "Secciones"] : demoCategories;
  const placeholder = connected ? t("Buscar secciones del portal") : "Busca postulantes, programas o tutores";
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("Todo");
  const [loading, setLoading] = useState(false);
  const [activeIndex, setActiveIndex] = useState(0);
  const results = useMemo(() => items.filter((item) => {
    const kind = item.kind || (item.route === "postulantes" ? "Postulantes" : item.route === "programas" ? "Programas" : "Tutores");
    return (category === "Todo" || kind === category) && normalize(`${item.title} ${item.detail}`).includes(normalize(query));
  }).slice(0, connected ? items.length : 10), [items, query, category, connected]);
  const groups = useMemo(() => categories.slice(1).map((name) => ({ name, items: results.filter((item) => (item.kind || (item.route === "postulantes" ? "Postulantes" : item.route === "programas" ? "Programas" : "Tutores")) === name) })).filter((group) => group.items.length), [results, connected]);

  useEffect(() => {
    if (!open) {
      if (ref.current?.open) ref.current.close();
      return;
    }
    setQuery("");
    setCategory("Todo");
    setActiveIndex(0);
    setLoading(!connected);
    if (!ref.current?.open) ref.current?.showModal();
    ref.current?.querySelector("input")?.focus();
    if (!connected) {
      const timer = window.setTimeout(() => setLoading(false), 360);
      return () => window.clearTimeout(timer);
    }
  }, [open, connected]);

  function handleKeyDown(event) {
    if (event.key === "Escape") { onClose(); return; }
    if (event.target.tagName !== "INPUT" || loading || !results.length) return;
    if (event.key === "ArrowDown") { event.preventDefault(); setActiveIndex((index) => Math.min(index + 1, results.length - 1)); }
    if (event.key === "ArrowUp") { event.preventDefault(); setActiveIndex((index) => Math.max(index - 1, 0)); }
    if (event.key === "Enter" && results[activeIndex]) { event.preventDefault(); onNavigate(results[activeIndex].route); onClose(); }
  }

  return (
    <dialog ref={ref} className="floating-search-dialog" aria-label={t("Buscar en el portal")} onClose={onClose} onClick={(event) => { if (event.target === ref.current) onClose(); }} onKeyDown={handleKeyDown}>
      <div className="floating-search-input"><Search alwaysOpen value={query} onChange={(event) => { setQuery(event.target.value); setActiveIndex(0); }} placeholder={placeholder} label={placeholder} /><kbd>Esc</kbd><button type="button" className="floating-icon-button" aria-label={t("Cerrar búsqueda")} onClick={onClose}><X size={16} /></button></div>
      <nav className="floating-search-categories" aria-label={t("Filtrar resultados")}>{categories.map((item) => <button type="button" key={item} className={category === item ? "active" : ""} aria-pressed={category === item} onClick={() => { setCategory(item); setActiveIndex(0); }}>{t(item)}</button>)}</nav>
      <div className="floating-search-results" aria-live="polite">{loading ? <ActionDialogSkeleton rows={3} /> : groups.length ? groups.map((group) => <section key={group.name}><h2>{t(group.name)}</h2>{group.items.map((item) => {
        const index = results.indexOf(item);
        const initials = item.title.split(/\s+/).slice(0, 2).map((part) => part[0]).join("").toUpperCase();
        return <button type="button" key={item.route + item.title} className={`floating-search-result ${activeIndex === index ? "active" : ""}`} onMouseEnter={() => setActiveIndex(index)} onClick={() => { onNavigate(item.route); onClose(); }}><span className={`floating-search-avatar ${group.name === "Programas" ? "program" : ""}`}>{group.name === "Programas" ? "" : initials}</span><span className="floating-search-copy"><strong>{item.title}</strong><small>{item.detail}</small></span>{group.name === "Postulantes" && <span className={`floating-search-risk ${item.risk?.toLowerCase()}`}>{item.risk}</span>}{group.name === "Programas" && <span className="floating-search-count">{item.count} postulantes</span>}{group.name === "Tutores" && <span className="floating-search-count">{t("Tutor")}</span>}<ArrowRight size={16} /></button>;
      })}</section>) : <p className="floating-search-empty">{t("No hay coincidencias. Prueba con otro nombre o categoría.")}</p>}</div>
      <footer className="floating-search-hints"><span><kbd>↑</kbd> <kbd>↓</kbd> {t("navegar")}</span><span><kbd>↵</kbd> {t("abrir")}</span><span><kbd>Esc</kbd> {t("cerrar")}</span></footer>
    </dialog>
  );
}
