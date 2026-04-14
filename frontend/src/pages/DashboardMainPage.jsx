import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';

import {
  downloadRunReport,
  getCursorSkyCoordinates,
  getPipelinePreviewUrl,
  getPipelineResult,
  getPipelineRuns,
  getPipelineRun,
  updateCandidateClassification,
} from '../services/api';
import '../styles/dashboard-main.css';

const ZOOM_PADDING_FACTOR = 0.7;
const CURSOR_LOOKUP_DEBOUNCE_MS = 90;

function buildFocusedViewBox(candidate, frameWidth, frameHeight) {
  const bbox = candidate?.bbox_px;
  if (!bbox) {
    return `0 0 ${frameWidth} ${frameHeight}`;
  }

  const padding = Math.max(bbox.width, bbox.height) * ZOOM_PADDING_FACTOR + 20;
  const xMin = Math.max(0, bbox.x_min - padding);
  const yMin = Math.max(0, bbox.y_min - padding);
  const xMax = Math.min(frameWidth, bbox.x_max + padding);
  const yMax = Math.min(frameHeight, bbox.y_max + padding);

  const width = Math.max(1, xMax - xMin);
  const height = Math.max(1, yMax - yMin);
  return `${xMin} ${yMin} ${width} ${height}`;
}

function getCandidateOverlayClass(candidate, isSelected) {
  let statusClass = 'overlay-debris-pending';
  if (candidate.classification === 'confirmed') {
    statusClass = 'overlay-debris-confirmed';
  } else if (candidate.classification === 'rejected') {
    statusClass = 'overlay-debris-rejected';
  }

  return `overlay-debris ${statusClass} ${isSelected ? 'overlay-debris-selected' : ''}`;
}

function parseViewBox(viewBoxValue, frameWidth, frameHeight) {
  if (!viewBoxValue || typeof viewBoxValue !== 'string') {
    return {
      x: 0,
      y: 0,
      width: frameWidth,
      height: frameHeight,
    };
  }

  const values = viewBoxValue.trim().split(/\s+/).map(Number);
  if (values.length !== 4 || values.some((value) => Number.isNaN(value))) {
    return {
      x: 0,
      y: 0,
      width: frameWidth,
      height: frameHeight,
    };
  }

  return {
    x: values[0],
    y: values[1],
    width: values[2],
    height: values[3],
  };
}

function formatRaDegToHms(raDeg) {
  if (!Number.isFinite(raDeg)) {
    return '-';
  }

  const raHours = ((raDeg / 15) % 24 + 24) % 24;
  const hours = Math.floor(raHours);
  const minutesFloat = (raHours - hours) * 60;
  const minutes = Math.floor(minutesFloat);
  let seconds = (minutesFloat - minutes) * 60;

  if (seconds >= 59.995) {
    seconds = 0;
    if (minutes === 59) {
      return `${String((hours + 1) % 24).padStart(2, '0')}h 00m 00.00s`;
    }
    return `${String(hours).padStart(2, '0')}h ${String(minutes + 1).padStart(2, '0')}m 00.00s`;
  }

  return `${String(hours).padStart(2, '0')}h ${String(minutes).padStart(2, '0')}m ${seconds.toFixed(2).padStart(5, '0')}s`;
}

function formatDecDegToDms(decDeg) {
  if (!Number.isFinite(decDeg)) {
    return '-';
  }

  const sign = decDeg < 0 ? '-' : '+';
  const absDec = Math.abs(decDeg);
  const degrees = Math.floor(absDec);
  const minutesFloat = (absDec - degrees) * 60;
  const minutes = Math.floor(minutesFloat);
  let seconds = (minutesFloat - minutes) * 60;

  if (seconds >= 59.995) {
    seconds = 0;
    if (minutes === 59) {
      return `${sign}${String(degrees + 1).padStart(2, '0')}d 00m 00.00s`;
    }
    return `${sign}${String(degrees).padStart(2, '0')}d ${String(minutes + 1).padStart(2, '0')}m 00.00s`;
  }

  return `${sign}${String(degrees).padStart(2, '0')}d ${String(minutes).padStart(2, '0')}m ${seconds.toFixed(2).padStart(5, '0')}s`;
}

function DashboardMainPage() {
  const [runId, setRunId] = useState('');
  const [runStatus, setRunStatus] = useState('No run selected');
  const [runError, setRunError] = useState('');
  const [result, setResult] = useState(null);
  const [previewError, setPreviewError] = useState('');
  const [actionError, setActionError] = useState('');
  const [selectedCandidateId, setSelectedCandidateId] = useState('');
  const [reportExportState, setReportExportState] = useState('idle');
  const [cursorTelemetry, setCursorTelemetry] = useState({
    visible: false,
    xPx: null,
    yPx: null,
    raDeg: null,
    decDeg: null,
    loading: false,
    error: '',
  });
  const [isCursorOverlayTopRight, setIsCursorOverlayTopRight] = useState(false);
  const cursorDebounceTimerRef = useRef(null);
  const cursorRequestSeqRef = useRef(0);

  useEffect(() => {
    let timerId;
    let isCancelled = false;

    const cleanup = () => {
      isCancelled = true;
      if (timerId) {
        window.clearTimeout(timerId);
      }
    };

    const resolveRunId = async () => {
      const latestRunId = localStorage.getItem('spotdebris_latest_run_id');
      if (latestRunId) {
        return latestRunId;
      }

      try {
        const runsPayload = await getPipelineRuns();
        const fallbackRunId = runsPayload?.runs?.[0]?.run_id;
        if (fallbackRunId) {
          localStorage.setItem('spotdebris_latest_run_id', fallbackRunId);
          return fallbackRunId;
        }
      } catch {
        // Handled by caller with generic run fetch error.
      }

      return '';
    };

    const fetchRun = async (targetRunId) => {
      try {
        const run = await getPipelineRun(targetRunId);
        if (isCancelled) {
          return;
        }

        setRunStatus(run.status || 'unknown');
        setRunError(run.error || '');
        setPreviewError('');
        setActionError('');

        if (run.status === 'completed' || run.status === 'failed') {
          const runResult = await getPipelineResult(targetRunId);
          if (isCancelled) {
            return;
          }
          setResult(runResult.result);
          return;
        }

        timerId = window.setTimeout(() => fetchRun(targetRunId), 2000);
      } catch {
        if (isCancelled) {
          return;
        }
        setRunError('Failed to fetch run details from backend.');
      }
    };

    const startRunTracking = async () => {
      const resolvedRunId = await resolveRunId();
      if (isCancelled) {
        return;
      }

      if (!resolvedRunId) {
        setRunStatus('No run selected');
        return;
      }

      setRunId(resolvedRunId);
      fetchRun(resolvedRunId);
    };

    startRunTracking();

    return cleanup;
  }, []);

  useEffect(() => {
    const firstCandidateId = result?.astride?.candidates?.[0]?.candidate_id;
    if (firstCandidateId) {
      setSelectedCandidateId(firstCandidateId);
      return;
    }

    setSelectedCandidateId('');
  }, [result?.astride?.candidates]);

  useEffect(() => {
    return () => {
      if (cursorDebounceTimerRef.current) {
        window.clearTimeout(cursorDebounceTimerRef.current);
      }
    };
  }, []);

  const handleClassifyCandidate = async (candidateId, classification) => {
    if (!runId) {
      return;
    }

    setActionError('');
    try {
      await updateCandidateClassification(runId, candidateId, classification);
      setResult((previousResult) => {
        if (!previousResult?.astride?.candidates) {
          return previousResult;
        }

        const updatedCandidates = previousResult.astride.candidates.map((candidate) => (
          candidate.candidate_id === candidateId
            ? { ...candidate, classification }
            : candidate
        ));

        return {
          ...previousResult,
          astride: {
            ...previousResult.astride,
            candidates: updatedCandidates,
          },
        };
      });
    } catch {
      setActionError('Failed to update candidate classification.');
    }
  };

  const handleExportReport = async (format) => {
    if (!runId) {
      return;
    }

    setReportExportState('running');
    setActionError('');

    try {
      await downloadRunReport(runId, format);
      setReportExportState('idle');
    } catch {
      setReportExportState('idle');
      setActionError('Failed to export report.');
    }
  };

  const streakCandidates = result?.astride?.candidates_count ?? '-';
  const candidateList = result?.astride?.candidates ?? [];
  const selectedCandidate = candidateList.find(
    (candidate) => candidate.candidate_id === selectedCandidateId,
  );
  const gaiaStars = result?.gaia_dr3?.stars_count ?? '-';
  const gaiaRawStars = result?.gaia_dr3?.stars_count_raw ?? '-';
  const gaiaOverlayCount = result?.gaia_dr3?.stars_overlay_count ?? '-';
  const gaiaMagLimit = result?.gaia_dr3?.magnitude_limit_g ?? '-';
  const gaiaRowLimit = result?.gaia_dr3?.row_limit ?? '-';
  const gaiaOverlayStars = result?.gaia_dr3?.stars_overlay ?? [];
  const isProcessing = runStatus === 'running' || runStatus === 'queued';
  const hasPreview = runStatus === 'completed' && runId;
  const previewUrl = hasPreview ? getPipelinePreviewUrl(runId) : '';
  const frameShape = result?.fits?.shape ?? [];
  const frameWidth = frameShape.length >= 2 ? frameShape[1] : null;
  const frameHeight = frameShape.length >= 2 ? frameShape[0] : null;
  const previewViewBox = (frameWidth && frameHeight)
    ? buildFocusedViewBox(selectedCandidate, frameWidth, frameHeight)
    : '';
  const fovWidthDeg = result?.fits?.fov_width_deg;
  const fovHeightDeg = result?.fits?.fov_height_deg;
  const fovLabel = Number.isFinite(fovWidthDeg) && Number.isFinite(fovHeightDeg)
    ? `${fovWidthDeg.toFixed(3)} x ${fovHeightDeg.toFixed(3)} deg`
    : 'FOV metadata unavailable';
  const raLabel = Number.isFinite(cursorTelemetry.raDeg)
    ? formatRaDegToHms(cursorTelemetry.raDeg)
    : '--';
  const decLabel = Number.isFinite(cursorTelemetry.decDeg)
    ? formatDecDegToDms(cursorTelemetry.decDeg)
    : '--';

  const handlePreviewMouseMove = (event) => {
    if (!hasPreview || !runId || !frameWidth || !frameHeight) {
      return;
    }

    const svgElement = event.currentTarget;
    const rect = svgElement.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) {
      return;
    }

    const relativeX = (event.clientX - rect.left) / rect.width;
    const relativeY = (event.clientY - rect.top) / rect.height;

    if (relativeX < 0 || relativeX > 1 || relativeY < 0 || relativeY > 1) {
      return;
    }

    // Keep the telemetry panel in bottom-right by default and move it to the
    // top-right only when cursor gets close to the panel area.
    const shouldMoveOverlayTop = relativeX > 0.7 && relativeY > 0.68;
    setIsCursorOverlayTopRight(shouldMoveOverlayTop);

    const activeViewBox = parseViewBox(previewViewBox, frameWidth, frameHeight);
    const xPx = activeViewBox.x + relativeX * activeViewBox.width;
    const yPx = activeViewBox.y + relativeY * activeViewBox.height;

    setCursorTelemetry((previous) => ({
      ...previous,
      visible: true,
      xPx,
      yPx,
      loading: true,
      error: '',
    }));

    if (cursorDebounceTimerRef.current) {
      window.clearTimeout(cursorDebounceTimerRef.current);
    }

    cursorDebounceTimerRef.current = window.setTimeout(async () => {
      const requestSequence = cursorRequestSeqRef.current + 1;
      cursorRequestSeqRef.current = requestSequence;

      try {
        const skyCoordinates = await getCursorSkyCoordinates(runId, xPx, yPx);
        if (cursorRequestSeqRef.current !== requestSequence) {
          return;
        }

        setCursorTelemetry((previous) => ({
          ...previous,
          visible: true,
          xPx: skyCoordinates.x_px,
          yPx: skyCoordinates.y_px,
          raDeg: skyCoordinates.ra_deg,
          decDeg: skyCoordinates.dec_deg,
          loading: false,
          error: '',
        }));
      } catch {
        if (cursorRequestSeqRef.current !== requestSequence) {
          return;
        }

        setCursorTelemetry((previous) => ({
          ...previous,
          visible: true,
          raDeg: null,
          decDeg: null,
          loading: false,
          error: 'WCS lookup unavailable',
        }));
      }
    }, CURSOR_LOOKUP_DEBOUNCE_MS);
  };

  const handlePreviewMouseLeave = () => {
    if (cursorDebounceTimerRef.current) {
      window.clearTimeout(cursorDebounceTimerRef.current);
    }

    cursorRequestSeqRef.current += 1;
    setIsCursorOverlayTopRight(false);
    setCursorTelemetry((previous) => ({
      ...previous,
      visible: false,
      loading: false,
      error: '',
    }));
  };

  useEffect(() => {
    if (!hasPreview) {
      return;
    }

    const preloadImage = new window.Image();
    preloadImage.onload = () => setPreviewError('');
    preloadImage.onerror = () => setPreviewError('Failed to load generated FITS preview image.');
    preloadImage.src = previewUrl;
  }, [hasPreview, previewUrl]);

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
              {hasPreview && frameWidth && frameHeight ? (
                <>
                  <svg
                    className="sky-preview-svg"
                    onMouseLeave={handlePreviewMouseLeave}
                    onMouseMove={handlePreviewMouseMove}
                    preserveAspectRatio="xMidYMid meet"
                    viewBox={previewViewBox}
                  >
                    <image
                      height={frameHeight}
                      href={previewUrl}
                      width={frameWidth}
                      x="0"
                      y="0"
                    />

                    {gaiaOverlayStars.map((star) => (
                      <circle
                        key={star.star_id}
                        className="overlay-star"
                        cx={star.x_px}
                        cy={star.y_px}
                        r="3"
                      />
                    ))}

                    {candidateList.map((candidate) => {
                      const bbox = candidate.bbox_px;
                      if (!bbox) {
                        return null;
                      }

                      const isSelected = candidate.candidate_id === selectedCandidateId;

                      return (
                        <rect
                          key={candidate.candidate_id}
                          className={getCandidateOverlayClass(candidate, isSelected)}
                          height={bbox.height}
                          onClick={() => setSelectedCandidateId(candidate.candidate_id)}
                          width={bbox.width}
                          x={bbox.x_min}
                          y={bbox.y_min}
                        />
                      );
                    })}
                  </svg>
                  <div className="sky-preview-overlay">
                    <span>FOV: {fovLabel}</span>
                  </div>
                  {cursorTelemetry.visible && (
                    <div className={`sky-cursor-overlay ${isCursorOverlayTopRight ? 'sky-cursor-overlay-top' : 'sky-cursor-overlay-bottom'}`}>
                      <span>Pixel: {cursorTelemetry.xPx?.toFixed(1)} / {cursorTelemetry.yPx?.toFixed(1)}</span>
                      <span>RA: {raLabel}</span>
                      <span>DEC: {decLabel}</span>
                      {cursorTelemetry.loading && <span>Resolving WCS...</span>}
                      {cursorTelemetry.error && <span>{cursorTelemetry.error}</span>}
                    </div>
                  )}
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
            {actionError && <p>Action error: {actionError}</p>}
          </article>

          <article className="panel panel-small">
            <h2>Detection analysis</h2>
            <p>ASTRiDE candidates: {streakCandidates}</p>

            {candidateList.length > 0 && (
              <button
                className="candidate-action-button"
                onClick={() => setSelectedCandidateId('')}
                type="button"
              >
                Reset to Full Frame View
              </button>
            )}

            {candidateList.length === 0 && (
              <p>No debris candidates currently available for manual validation.</p>
            )}

            {candidateList.length > 0 && (
              <ul className="candidate-list">
                {candidateList.map((candidate) => {
                  const isSelected = candidate.candidate_id === selectedCandidateId;
                  const classification = candidate.classification || 'pending';
                  const hasCandidateCoordinates = Number.isFinite(candidate.center_ra_deg)
                    && Number.isFinite(candidate.center_dec_deg);
                  const candidateCoordinatesLabel = hasCandidateCoordinates
                    ? `RA ${formatRaDegToHms(candidate.center_ra_deg)} | DEC ${formatDecDegToDms(candidate.center_dec_deg)}`
                    : 'RA/DEC unavailable';

                  return (
                    <li className="candidate-item" key={candidate.candidate_id}>
                      <button
                        className={`candidate-select-button ${isSelected ? 'candidate-selected' : ''}`}
                        onClick={() => setSelectedCandidateId(candidate.candidate_id)}
                        type="button"
                      >
                        <span className="candidate-title">{candidate.candidate_id} ({classification})</span>
                        <span className="candidate-coordinates">{candidateCoordinatesLabel}</span>
                      </button>

                      <div className="candidate-actions-row">
                        <button
                          className="candidate-action-button"
                          onClick={() => handleClassifyCandidate(candidate.candidate_id, 'confirmed')}
                          type="button"
                        >
                          Confirm Debris
                        </button>
                        <button
                          className="candidate-action-button candidate-action-secondary"
                          onClick={() => handleClassifyCandidate(candidate.candidate_id, 'rejected')}
                          type="button"
                        >
                          Reject
                        </button>
                      </div>
                    </li>
                  );
                })}
              </ul>
            )}
          </article>

          <article className="panel panel-small">
            <h2>Astrometric properties</h2>
            <p>Gaia DR3 stars in FOV: {gaiaStars}</p>
            <p>Gaia DR3 raw stars (before mag filter): {gaiaRawStars}</p>
            <p>Gaia overlays rendered on image: {gaiaOverlayCount}</p>
            <p>Gaia G magnitude limit: {gaiaMagLimit}</p>
            <p>Gaia query row limit: {gaiaRowLimit}</p>

            <div className="report-actions-row">
              <button
                className="candidate-action-button"
                disabled={reportExportState === 'running'}
                onClick={() => handleExportReport('json')}
                type="button"
              >
                Export JSON
              </button>
              <button
                className="candidate-action-button candidate-action-secondary"
                disabled={reportExportState === 'running'}
                onClick={() => handleExportReport('csv')}
                type="button"
              >
                Export CSV
              </button>
            </div>
          </article>
        </section>
      </div>
    </main>
  );
}

export default DashboardMainPage;
