import { LabelInput } from "../../components/ui/LabelInput.jsx";
import { usePortalLanguage } from "../../services/portalLanguage.jsx";
import { useEffect, useState } from "react";
import { portalApi } from "../../services/portalApi.js";

const pageSize = 25;

export function ConnectedPrograms({ onSessionExpired }) {
  const { locale, t } = usePortalLanguage();
  const [page, setPage] = useState(0);
  const [listing, setListing] = useState(null);
  const [refresh, setRefresh] = useState(0);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [listError, setListError] = useState("");
  const [saveError, setSaveError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setListError("");
    portalApi.programs(page * pageSize, pageSize, controller.signal)
      .then((result) => { if (!controller.signal.aborted) setListing(result); })
      .catch((error) => {
        if (controller.signal.aborted) return;
        if (error.status === 401) onSessionExpired();
        else setListError(error.message);
      })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [page, refresh, onSessionExpired]);

  async function save(event) {
    event.preventDefault();
    const form = event.currentTarget;
    setSaving(true);
    setSaveError("");
    setNotice("");
    try {
      const program = await portalApi.createProgram(Object.fromEntries(new FormData(form)));
      form.reset();
      setNotice(`Programa creado: ${program.name}.`);
      setRefresh((previous) => previous + 1);
    } catch (error) {
      if (error.status === 401) onSessionExpired();
      else setSaveError(error.message);
    } finally {
      setSaving(false);
    }
  }

  return (
    <section aria-labelledby="programs-heading">
      <h2 id="programs-heading">{t("Programas de maestría")}</h2>
      <div className="connected-programs">
        <div className="card" aria-busy={loading}>
          {loading && <p role="status">{t("Cargando programas…")}</p>}
          {listError && <p role="alert">{listError} <button type="button" onClick={() => setRefresh((value) => value + 1)}>{t("Reintentar")}</button></p>}
          {!loading && !listError && listing && (
            <>
              {listing.items.length ? (
                <ul className="connected-program-list">
                  {listing.items.map((program) => (
                    <li key={program.id}>
                      <strong>{program.name}</strong>
                      <span>{program.code} · {program.active ? t("Activo") : t("Inactivo")}</span>
                      {program.description && <p>{program.description}</p>}
                    </li>
                  ))}
                </ul>
              ) : <p>{t("Aún no hay programas.")}</p>}
              {listing.total > pageSize && (
                <nav className="connected-pagination" aria-label={t("Páginas de programas")}>
                  <button className="button button-light" type="button" disabled={page === 0} onClick={() => setPage(page - 1)}>{t("Anterior")}</button>
                  <span>{t("Página")} {page + 1} {t("de")} {Math.ceil(listing.total / pageSize)}</span>
                  <button className="button button-light" type="button" disabled={(page + 1) * pageSize >= listing.total} onClick={() => setPage(page + 1)}>{t("Siguiente")}</button>
                </nav>
              )}
            </>
          )}
        </div>
        <form className="card auth-form" onSubmit={save}>
          <h3>{t("Nuevo programa")}</h3>
          <LabelInput className="field"><span>{t("Código")}</span><input name="code" maxLength={32} placeholder="Ej. M-DATOS" required /></LabelInput>
          <LabelInput className="field"><span>{t("Nombre")}</span><input name="name" maxLength={160} required /></LabelInput>
          <LabelInput className="field"><span>{t("Descripción")}</span><textarea name="description" maxLength={1000} rows={4} /></LabelInput>
          {saveError && <p role="alert">{saveError}</p>}
          {notice && <p role="status">{notice}</p>}
          <button className="button button-primary" type="submit" disabled={saving}>{saving ? t("Guardando…") : t("Guardar programa")}</button>
        </form>
      </div>
    </section>
  );
}
