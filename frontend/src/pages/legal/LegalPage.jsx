import { Link } from "react-router-dom";
import "../../styles/Common.css";
import "../../styles/Legal.css";

export default function LegalPage({ title, children }) {
  return (
    <div className="cf-dashboard cf-legal">
      <main className="cf-legal-content">
        <strong>CareFlow · Hospital Operations</strong>
        <h1>{title}</h1>

        {children}

        <nav className="cf-footer-links" aria-label="CareFlow links">
          <Link to="/login">Sign In</Link>
          <Link to="/register">Register</Link>
          <Link to="/privacy">Privacy Policy</Link>
          <Link to="/terms">Terms of Service</Link>
        </nav>
      </main>
    </div>
  );
}
