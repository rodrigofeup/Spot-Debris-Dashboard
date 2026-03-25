import { Link } from 'react-router-dom';

import '../styles/dashboard-main.css';

function DashboardMainPage() {
  return (
    <main className="app-page">
      <div className="dashboard-main-layout">
        <div className="dashboard-header-row">
          <h1>Dashboard Main</h1>
          <Link className="history-button" to="/dashboard/history">History</Link>
        </div>

        <section className="dashboard-grid">
          <article className="panel panel-large">
            <h2>Sky Frame Preview</h2>
            <p>
              .fits image will appear here after upload and catalog processing.
            </p>
          </article>

          <article className="panel panel-small">
            <h2>Detection analysis</h2>
            <p>Candidate analysis will appear here.</p>
          </article>

          <article className="panel panel-small">
            <h2>Astrometric properties</h2>
            <p>
              Right ascension, declination, magnitude, attitude and other
              elements will appear here.
            </p>
          </article>
        </section>
      </div>
    </main>
  );
}

export default DashboardMainPage;
