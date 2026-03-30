import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';

import { getPipelineResult, getPipelineRun } from '../services/api';
import '../styles/dashboard-main.css';

function DashboardMainPage() {
  const [runStatus, setRunStatus] = useState('No run selected');
  const [runError, setRunError] = useState('');
  const [result, setResult] = useState(null);

  useEffect(() => {
    const runId = localStorage.getItem('spotdebris_latest_run_id');
    let timerId;
    let isCancelled = false;

    const cleanup = () => {
      isCancelled = true;
      if (timerId) {
        window.clearTimeout(timerId);
      }
    };

    if (!runId) {
      setRunStatus('No run selected');
      return cleanup;
    }

    const fetchRun = async () => {
      try {
        const run = await getPipelineRun(runId);
        if (isCancelled) {
          return;
        }

        setRunStatus(run.status || 'unknown');
        setRunError(run.error || '');

        if (run.status === 'completed' || run.status === 'failed') {
          const runResult = await getPipelineResult(runId);
          if (isCancelled) {
            return;
          }
          setResult(runResult.result);
          return;
        }

        timerId = window.setTimeout(fetchRun, 2000);
      } catch {
        if (isCancelled) {
          return;
        }
        setRunError('Failed to fetch run details from backend.');
      }
    };

    fetchRun();

    return cleanup;
  }, []);

  const streakCandidates = result?.astride?.candidates_count ?? '-';
  const gaiaStars = result?.gaia_dr3?.stars_count ?? '-';
  const isProcessing = runStatus === 'running' || runStatus === 'queued';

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
            <p>Run status: {runStatus}</p>
            {isProcessing && (
              <p className="run-processing">Processing pipeline...</p>
            )}
            {runError && <p>Run error: {runError}</p>}
          </article>

          <article className="panel panel-small">
            <h2>Detection analysis</h2>
            <p>ASTRiDE candidates: {streakCandidates}</p>
          </article>

          <article className="panel panel-small">
            <h2>Astrometric properties</h2>
            <p>Gaia DR3 stars in FOV: {gaiaStars}</p>
          </article>
        </section>
      </div>
    </main>
  );
}

export default DashboardMainPage;
