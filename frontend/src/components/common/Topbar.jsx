import { useEffect, useState } from "react";
import { getCurrentUser } from "../../api/auth";
import "../../styles/Common.css";

export default function Topbar({ children, onProfileLoaded }) {
  const [profile, setProfile] = useState(null);
  const [profileMessage, setProfileMessage] = useState("Loading profile…");
  const [avatarFailed, setAvatarFailed] = useState(false);

  useEffect(() => {
    let active = true;
    async function loadProfile() {
      try {
        const user = await getCurrentUser();
        if (typeof user.name !== "string" || !user.name.trim()) {
          throw new Error("Invalid profile");
        }
        if (active) {
          setProfile(user);
          onProfileLoaded?.(user);
          setProfileMessage("");
        }
      } catch {
        if (active) {
          setProfileMessage("Profile unavailable");
          onProfileLoaded?.(null);
        }
      }
    }
    loadProfile();
    return () => {
      active = false;
    };
  }, [onProfileLoaded]);

  return (
    <header className="cf-topbar">
      <div className="cf-topbar-right">

        {children}

        <div className="cf-profile">
          <div className="cf-profile-text" aria-live="polite">
            <strong>{profile?.name ?? "Account"}</strong>
            {profileMessage && <span>{profileMessage}</span>}
          </div>

          <div className="cf-avatar" aria-hidden="true">
            {typeof profile?.avatar === "string" && profile.avatar && !avatarFailed ? (
              <img src={profile.avatar} alt="" onError={() => setAvatarFailed(true)} />
            ) : (
              <span className="material-symbols-outlined">person</span>
            )}
          </div>
        </div>
      </div>
    </header>
  );
}
