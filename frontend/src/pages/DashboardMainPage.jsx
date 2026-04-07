import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';

import {
  getPipelinePreviewUrl,
  getPipelineResult,
  getPipelineRun,
} from '../services/api';
import '../styles/dashboard-main.css';

function DashboardMainPage() {
  const [runId, setRunId] = useState('');
  const [runStatus, setRunStatus] = useState('No run selected');
  const [runError, setRunError] = useState('');
  const [result, setResult] = useState(null);
  const [previewError, setPreviewError] = useState('');

  useEffect(() => {
    const latestRunId = localStorage.getItem('spotdebris_latest_run_id');
    let timerId;
    let isCancelled = false;

    const cleanup = () => {
      isCancelled = true;
      if (timerId) {
        window.clearTimeout(timerId);
      }
    };

    if (!latestRunId) {
      setRunStatus('No run selected');
      return cleanup;
    }

    setRunId(latestRunId);

    const fetchRun = async () => {
      try {
        const run = await getPipelineRun(latestRunId);
        if (isCancelled) {
          return;
        }

        setRunStatus(run.status || 'unknown');
        setRunError(run.error || '');

        if (run.status === 'completed' || run.status === 'failed') {
          const runResult = await getPipelineResult(latestRunId);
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
  const gaiaRawStars = result?.gaia_dr3?.stars_count_raw ?? '-';
  const gaiaMagLimit = result?.gaia_dr3?.magnitude_limit_g ?? '-';
  const gaiaRowLimit = result?.gaia_dr3?.row_limit ?? '-';
  const isProcessing = runStatus === 'running' || runStatus === 'queued';
  const hasPreview = runStatus === 'completed' && runId;
  const previewUrl = hasPreview ? getPipelinePreviewUrl(runId) : '';
  const fovWidthDeg = result?.fits?.fov_width_deg;
  const fovHeightDeg = result?.fits?.fov_height_deg;
  const fovLabel = Number.isFinite(fovWidthDeg) && Number.isFinite(fovHeightDeg)
    ? `${fovWidthDeg.toFixed(3)} x ${fovHeightDeg.toFixed(3)} deg`
    : 'FOV metadata unavailable';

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
            <div className="sky-preview-shell">
              {hasPreview ? (
                <>
                  <img
                    alt="FITS sky frame preview"
                    className="sky-preview-image"
                    src={previewUrl}
                    onError={() => {
                      setPreviewError('Failed to load generated FITS preview image.');
                    }}
                  />
                  <div className="sky-preview-overlay">
                    <span>FOV: {fovLabel}</span>
                  </div>
                </>
              ) : (
                <p className="sky-preview-placeholder">
                  .fits image will appear here after upload and catalog processing.
                </p>
              )}
            </div>
            <p className="run-status-text">Run status: {runStatus}</p>
            {isProcessing && (
              <p className="run-processing">Processing pipeline...</p>
            )}
            {runError && <p>Run error: {runError}</p>}
            {previewError && <p>Preview error: {previewError}</p>}
          </article>

          <article className="panel panel-small">
            <h2>Detection analysis</h2>
            <p>ASTRiDE candidates: {streakCandidates}</p>
          </article>

          <article className="panel panel-small">
            <h2>Astrometric properties</h2>
            <p>Gaia DR3 stars in FOV: {gaiaStars}</p>
            <p>Gaia DR3 raw stars (before mag filter): {gaiaRawStars}</p>
            <p>Gaia G magnitude limit: {gaiaMagLimit}</p>
            <p>Gaia query row limit: {gaiaRowLimit}</p>
          </article>
        </section>
      </div>
    </main>
  );
}

export default DashboardMainPage;
