import { useState, useRef } from "react";
import { logoutUser } from "../../api/auth";
import "../../styles/LogoutButton.css";

/** Provide a sign-out control with a pending state and visible request errors. */
function LogoutButton() {
    const [loading, setLoading] = useState(false);
    const [error, setError] = useState(null);
    const submittingRef = useRef(false);

    /** End the session once and redirect to login after confirmation. */
    async function handleLogout() {
        if (submittingRef.current) {
            return;
        }

        submittingRef.current = true;
        setLoading(true);
        setError(null);

        try {
            await logoutUser();

            window.location.replace("/login");
        } catch (err) {
            setError(err.message);
            submittingRef.current = false;
            setLoading(false);
        }
    }

    return (
        <div className="cf-logout-container">
            <button
                type="button"
                className="cf-logout-button"
                onClick={handleLogout}
                disabled={loading}
                aria-label={loading ? "Logging out" : "Logout"}
            >
                <span
                    className="material-symbols-outlined"
                    aria-hidden="true"
                >
                    logout
                </span>

                <span className="cf-logout-label">
                    {loading ? "Logging out..." : "Logout"}
                </span>
            </button>

            {error && (
                <p className="cf-logout-error" role="alert">
                    {error}
                </p>
            )}
        </div>
    );
}

export default LogoutButton;