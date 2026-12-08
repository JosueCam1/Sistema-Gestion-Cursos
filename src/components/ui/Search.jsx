import { useRef, useState } from "react";

function Lens() {
  return <svg className="seek-lens" width="20" height="20" viewBox="0 0 18 18" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round"><circle cx="7.6" cy="7.6" r="5.4"/><path d="m11.6 11.6 3.8 3.8"/></svg>;
}

/* Adapted from Bencho's Search/Seek. One object changes width: the
   same lens stays inset, and the 48px circle becomes a pill without
   changing height. The live control keeps mobile typing and filters. */
export function Search({ label, value, onChange, placeholder = label, alwaysOpen = false, className = "" }) {
  const [open, setOpen] = useState(false);
  const entry = useRef(null);
  const trigger = useRef(null);
  const expanded = alwaysOpen || open || Boolean(value);
  return <div className={`portal-search ${className}`} data-open={expanded} data-inline={!alwaysOpen}>
    <Lens />
    <input ref={entry} type="search" className="seek-field" tabIndex={expanded ? 0 : -1}
      aria-hidden={!expanded || undefined} aria-label={label} placeholder={placeholder} value={value}
      onChange={onChange} onFocus={() => setOpen(true)}
      onBlur={(event) => { if (!event.currentTarget.parentNode.contains(event.relatedTarget)) setOpen(false); }}
      onKeyDown={(event) => {
        if (event.key !== "Escape" || alwaysOpen) return;
        event.preventDefault();
        if (value) { onChange({ target:{ value:"" }, currentTarget:{ value:"" } }); return; }
        setOpen(false); entry.current.blur();
        requestAnimationFrame(() => trigger.current?.focus());
      }} />
    {!expanded && <button ref={trigger} className="seek-hit" type="button" aria-label={label} title={label}
      onClick={() => { setOpen(true); entry.current?.focus(); }} />}
  </div>;
}

export function SearchTrigger({ label, onClick }) {
  return <button type="button" className="portal-search portal-search-launch" aria-label={label}
    aria-haspopup="dialog" aria-keyshortcuts="Control+K Meta+K" title={label + " (Ctrl+K)"} onClick={onClick}><Lens /></button>;
}
