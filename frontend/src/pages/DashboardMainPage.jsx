import { Link } from 'react-router-dom';

import BrowserShell from '../components/BrowserShell';
import '../styles/dashboard-main.css';

function DashboardMainPage() {
  return (
    <BrowserShell currentPath="/dashboard/main">
      <div className="dashboard-main-layout">
        <div className="dashboard-header-row">
          <h1>Dashboard Main</h1>
          <Link className="history-button" to="/dashboard/history">HISTORY</Link>
        </div>

        <section className="dashboard-grid">
          <article className="panel panel-large">
            <h2>Sky Frame Preview</h2>
            <p>
              This panel will host the FITS frame visualizer and streak overlays in a
              later milestone.
            </p>
          </article>

          <article className="panel panel-small">
            <h2>Detection Summary</h2>
            <p>Mock metrics and quality checks will appear here.</p>
          </article>

          <article className="panel panel-small">
            <h2>Pipeline State</h2>
            <p>ASTRiDE and Gaia DR3 integration is intentionally pending.</p>
          </article>
        </section>
      </div>
    </BrowserShell>
  );
}

export default DashboardMainPage;
