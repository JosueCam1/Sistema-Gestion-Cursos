import { usePortalLanguage } from "../../services/portalLanguage.jsx";

export function PortalLoading({ metrics = false }) {
  const { t } = usePortalLanguage();
  return <div className="portal-loading">
    <span className="portal-visually-hidden" role="status">{t("Cargando tus datos…")}</span>
    <div className={metrics ? "portal-placeholder-grid" : "portal-placeholder-list"} aria-hidden="true">
      {Array.from({ length: metrics ? 4 : 3 }, (_, index) => <div className="portal-placeholder-card" key={index}>
        <span /><span />
      </div>)}
    </div>
  </div>;
}
