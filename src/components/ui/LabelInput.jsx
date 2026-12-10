import { Children, isValidElement } from "react";

/* Adapted from Bencho's Label input: one outline, with a persistent label
   above the border at every width. The portal version keeps native
   form controls, browser autofill, validation and keyboard behavior. */
export function LabelInput({ children, className = "", ...attributes }) {
  const parts = Children.toArray(children);
  const index = parts.findIndex((part) => isValidElement(part) && (
    ["input", "select", "textarea"].includes(part.type) ||
    part.props.className === "auth-input-icon"
  ));
  if (index < 0) return <label className={className} {...attributes}>{children}</label>;
  const control = parts[index];
  const label = parts.slice(0, index);
  const help = parts.slice(index + 1);
  return (
    <label {...attributes} className={`field lbi ${className}`.trim()}>
      <span className="lbi-caption">{label}</span>
      {control}
      {help}
    </label>
  );
}
