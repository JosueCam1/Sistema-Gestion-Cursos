import { useEffect, useId, useRef, useState } from "react";
import { FileText, UploadCloud, X } from "lucide-react";
import { usePortalLanguage } from "../../services/portalLanguage.jsx";

export const photoTypes = ["image/jpeg", "image/png", "image/webp"];
export const materialTypes = ["application/pdf", "image/png", "image/jpeg"];

export function PortalFilePicker({ file, onChange, types, maxMiB, help, disabled = false }) {
  const { locale, t } = usePortalLanguage();
  const id = useId();
  const input = useRef(null);
  const depth = useRef(0);
  const [dragging, setDragging] = useState(false);
  const [error, setError] = useState("");
  const [preview, setPreview] = useState(null);
  useEffect(() => {
    if (!file?.type.startsWith("image/")) return;
    const url = URL.createObjectURL(file);
    setPreview({ file, url });
    return () => URL.revokeObjectURL(url);
  }, [file]);

  function choose(files) {
    const next = files[0];
    if (disabled || !next) return;
    let failure = "";
    if (files.length !== 1) failure = "Selecciona un solo archivo.";
    else if (!next.size) failure = "El archivo está vacío.";
    else if (next.size > maxMiB * 1024 * 1024) failure = "El archivo supera el tamaño permitido.";
    else if (!types.includes(next.type)) failure = "El formato del archivo no es compatible.";
    else if (next.name.length > 160 || [...next.name].some((c) => c.charCodeAt(0) < 32 || c === "/" || c.charCodeAt(0) === 92))
      failure = "El nombre del archivo no es válido.";
    setError(failure);
    onChange(failure ? null : next);
  }

  const isFileDrag = (event) => Array.from(event.dataTransfer.types).includes("Files");
  return <div className="portal-file">
    <div className={"portal-dropzone" + (dragging && !disabled ? " portal-dropzone-active" : "")}
      onDragEnter={(event) => {
        if (!isFileDrag(event)) return;
        event.preventDefault(); depth.current += 1;
        if (!disabled) setDragging(true);
      }} onDragOver={(event) => {
        if (!isFileDrag(event)) return;
        event.preventDefault();
        event.dataTransfer.dropEffect = disabled ? "none" : "copy";
      }} onDragLeave={() => {
        depth.current = Math.max(depth.current - 1, 0);
        if (!depth.current) setDragging(false);
      }} onDrop={(event) => {
        if (!event.dataTransfer.files.length && !isFileDrag(event)) return;
        event.preventDefault(); depth.current = 0; setDragging(false);
        choose(event.dataTransfer.files);
      }}>
      <input ref={input} id={id} className="portal-visually-hidden" type="file" disabled={disabled}
        aria-describedby={id + "-help" + (error ? " " + id + "-error" : "")}
        accept={types.join(",")} onChange={(event) => {
          choose(event.currentTarget.files);
          event.currentTarget.value = "";
        }} />
      <label htmlFor={id} className="portal-dropzone-label">
        <UploadCloud size={22} aria-hidden="true" />
        <strong>{t("Elegir archivo")}</strong>
        <small>{t("o arrástralo aquí")}</small>
      </label>
      <small id={id + "-help"} className="portal-file-help">{help}</small>
    </div>
    {error && <p id={id + "-error"} className="portal-file-error" role="alert">{t(error)}</p>}
    {file && <div className="portal-file-selection">
      {preview?.file === file ? <img src={preview.url} alt={t("Vista previa del archivo")} /> : <FileText size={24} aria-hidden="true" />}
      <span><strong>{file.name}</strong><small>{new Intl.NumberFormat(locale, { maximumFractionDigits: 1 }).format(Math.max(0.1, file.size / 1024))} KB</small></span>
      <button type="button" className="icon-button" disabled={disabled} aria-label={t("Quitar archivo seleccionado")}
        onClick={() => { onChange(null); setError(""); input.current?.focus(); }}><X size={18} aria-hidden="true" /></button>
    </div>}
  </div>;
}
