import { createContext, useCallback, useContext, useRef, useState } from "react";
import { CircleCheck, X } from "lucide-react";
import { usePortalLanguage } from "../../services/portalLanguage.jsx";

const ToastContext = createContext(() => {});

export function usePortalToast() {
  return useContext(ToastContext);
}

export function PortalToasts({ children }) {
  const { locale, t } = usePortalLanguage();
  const [notices, setNotices] = useState([]);
  const [announcement, setAnnouncement] = useState(null);
  const sequence = useRef(0);
  const publish = useCallback((text) => {
    const item = { id: ++sequence.current, text };
    setNotices((previous) => [...previous.slice(-3), item]);
    setAnnouncement(item);
  }, []);
  const message = (item) => typeof item.text === "string" ? t(item.text) : item.text[locale];
  return <ToastContext.Provider value={publish}>
    {children}
    <div role="status" aria-atomic="true" className="portal-visually-hidden">
      {announcement && <span key={announcement.id}>{message(announcement)}</span>}
    </div>
    {notices.length > 0 && <section className="portal-toast-stack" aria-label={t("Confirmaciones recientes")}>
      <ul>{notices.map((item) => <li key={item.id} className="portal-toast">
        <CircleCheck size={20} aria-hidden="true" />
        <span>{message(item)}</span>
        <button className="icon-button" type="button" aria-label={t("Cerrar confirmación") + ": " + message(item)}
          onClick={() => setNotices((previous) => previous.filter((notice) => notice.id !== item.id))}><X size={17} aria-hidden="true" /></button>
      </li>)}</ul>
    </section>}
  </ToastContext.Provider>;
}
