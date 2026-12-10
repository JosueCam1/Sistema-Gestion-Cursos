import { LabelInput } from "../components/ui/LabelInput.jsx";
import { usePortalToast } from "../components/ui/PortalToasts.jsx";
import { useState } from "react";
import { Globe2, ShieldCheck } from "lucide-react";
import { Avatar } from "../components/ui.jsx";
import { Section } from "../components/board/BoardPrimitives.jsx";
import { avatarUrl, portalApi } from "../services/portalApi.js";

import { PortalFilePicker, photoTypes } from "../components/ui/PortalFilePicker.jsx";

export function ProfileAvatar({ profile, initials, size = "small" }) {
  const [broken, setBroken] = useState(null);
  if (!profile.avatar_version || broken === profile.avatar_version) {
    return <Avatar initials={initials} tone="violet" size={size} />;
  }
  return <img className={`profile-avatar profile-avatar-${size}`} alt=""
    src={avatarUrl(profile.avatar_version)} onError={() => setBroken(profile.avatar_version)} />;
}

export function ConnectedProfile({ profile, initials, roles, onProfileChange, onSessionExpired }) {
  const toast = usePortalToast();
  const [result, setResult] = useState(null);
  const [waiting, setWaiting] = useState("");
  const [language, setLanguage] = useState(profile.locale || "es");
  const [photo, setPhoto] = useState(null);
  const admin = profile.roles.includes("administrador") && !profile.source_managed;
  const tr = (es, en) => profile.locale === "en" ? en : es;

  async function save(area, request, success) {
    if (waiting) return false;
    setWaiting(area);
    setResult(null);
    try {
      onProfileChange(await request());
      toast(success);
      return true;
    } catch (failure) {
      if (failure.status === 401) onSessionExpired();
      else setResult({ area, error: true, es: failure.message, en: {
        409: "This email is already registered or the profile changed in another session.",
        413: "Choose a photo no larger than 2 MB.",
        415: "Choose a JPG, PNG or WebP photo.",
        422: "Check the fields or choose a valid image.",
      }[failure.status] || "The change could not be saved." });
      return false;
    } finally {
      setWaiting("");
    }
  }

  function feedback(area) {
    if (result?.area !== area) return null;
    return <p className="profile-feedback" role={result.error ? "alert" : "status"}>{tr(result.es, result.en)}</p>;
  }

  function updateIdentity(event) {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    save("identity", () => portalApi.updateProfile({
      name: values.get("name").trim(), email: values.get("email").trim(),
    }), { es: "Nombre y correo actualizados.", en: "Name and email updated." });
  }

  return <div className="connected-profile">
    <Section marker="01" title={tr("Datos de la cuenta", "Account details")}>
      <p className="profile-help">{admin
        ? tr("Puedes corregir tu nombre y tu correo institucional.", "You can change your name and institutional email.")
        : profile.source_managed
          ? tr("Tu nombre y correo se administran en admisiones.", "Admissions manages your name and email.")
          : tr("Solo administración puede cambiar tu nombre o tu correo.", "Only an administrator can change your name or email.")}</p>
      {admin ? <form key={profile.name + "\n" + profile.email} className="auth-form profile-form" onSubmit={updateIdentity}>
        <div className="profile-fields">
          <LabelInput className="field"><span>{tr("Nombre completo", "Full name")}</span>
            <input name="name" defaultValue={profile.name} required maxLength={160} autoComplete="name" /></LabelInput>
          <LabelInput className="field"><span>{tr("Correo institucional", "Institutional email")}</span>
            <input name="email" defaultValue={profile.email} required maxLength={254} type="email" autoComplete="email" /></LabelInput>
        </div>
        <button type="submit" className="button button-primary" disabled={Boolean(waiting)}>
          {tr("Guardar datos de la cuenta", "Save account details")}</button>
      </form> : <dl className="profile-fields profile-data">
        <div><dt>{tr("Nombre completo", "Full name")}</dt><dd>{profile.name}</dd></div>
        <div><dt>{tr("Correo institucional", "Institutional email")}</dt><dd>{profile.email}</dd></div>
      </dl>}
      <div className="profile-role"><ShieldCheck size={16} aria-hidden="true" />
        <span>{tr("Roles asignados", "Assigned roles")}: <strong>{roles.join(", ")}</strong></span></div>
      {feedback("identity")}
    </Section>
    <Section marker="02" title={tr("Foto de perfil", "Profile photo")}>
      <div className="profile-photo">
        <ProfileAvatar profile={profile} initials={initials} size="large" />
        <form className="auth-form profile-form" onSubmit={async (event) => {
          event.preventDefault();
          if (photo && await save("photo", () => portalApi.uploadAvatar(photo),
            { es: "Foto actualizada.", en: "Photo updated." })) {
            setPhoto(null);
          }
        }}>
          <PortalFilePicker file={photo} types={photoTypes} maxMiB={2} disabled={Boolean(waiting)}
            onChange={(file) => { setPhoto(file); setResult(null); }}
            help={tr("JPG, PNG o WebP · hasta 2 MB.", "JPG, PNG or WebP · up to 2 MB.")} />
          <div className="profile-actions">
            <button type="submit" className="button button-primary" disabled={Boolean(waiting) || !photo}>
              {tr("Guardar foto", "Save photo")}</button>
            {profile.avatar_version && <button type="button" className="button button-light" disabled={Boolean(waiting)}
              onClick={async () => {
                if (await save("photo", portalApi.removeAvatar, { es: "Foto eliminada.", en: "Photo removed." })) {
                  setPhoto(null);
                }
              }}>{tr("Quitar foto", "Remove photo")}</button>}
          </div>
        </form>
      </div>
      {feedback("photo")}
    </Section>
    <Section marker="03" title={tr("Idioma", "Language")}>
      <form className="auth-form profile-form" onSubmit={(event) => {
        event.preventDefault();
        save("language", () => portalApi.updateProfile({ locale: language }),
          { es: "Idioma guardado.", en: "Language saved." });
      }}>
        <LabelInput className="field"><span><Globe2 size={16} aria-hidden="true" /> {tr("Idioma de la interfaz", "Interface language")}</span>
          <select value={language} onChange={(event) => setLanguage(event.target.value)}>
            <option value="es" lang="es">Español</option><option value="en" lang="en">English</option>
          </select>
        </LabelInput>
        <button type="submit" className="button button-primary" disabled={Boolean(waiting) || language === (profile.locale || "es")}>
          {tr("Guardar idioma", "Save language")}</button>
      </form>
      {feedback("language")}
    </Section>
  </div>;
}
