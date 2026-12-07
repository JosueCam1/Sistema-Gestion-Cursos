import { MessageCircle } from "lucide-react";
import { usePortalLanguage } from "../../services/portalLanguage.jsx";

export function NoraShortcut({ chatUrl, item, onOpen, disabled = false }) {
  const { t } = usePortalLanguage();
  const label = t("Consultar con NORA");
  const content = <><MessageCircle aria-hidden="true" size={18} /><span>{label}</span></>;
  // The number belongs to the institution. Only the item ID is prefilled, never
  // its title, a user's details or the contents of a submission.
  const trusted = /^https:\/\/wa\.me\/[1-9][0-9]{7,14}$/.test(chatUrl ?? "");
  if (trusted && !disabled) {
    const href = item ? chatUrl + "?text=" + encodeURIComponent("NORA " + item.id) : chatUrl;
    return <a className="button button-light nora-shortcut" href={href} target="_blank"
      rel="noopener noreferrer">{content}<span className="portal-visually-hidden"> ({t("abre WhatsApp")})</span></a>;
  }
  return <button className="button button-light nora-shortcut" type="button" disabled={disabled}
    onClick={() => onOpen?.(item)}>{content}</button>;
}
