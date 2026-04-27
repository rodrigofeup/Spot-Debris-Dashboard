import { useEffect, useMemo, useRef, useState } from 'react';
import { Link } from 'react-router-dom';

import appLogo from '../assets/spotdebris-logo.svg';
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
const CURSOR_LOOKUP_DEBOUNCE_MS = 180;
const GAIA_QUERY_MAG_MIN = 6.0;
const GAIA_RENDER_STAR_LIMIT = 1200;
const PREVIEW_GAMMA_MIN = 0.2;
const PREVIEW_GAMMA_MAX = 3.0;

function clamp(value, min, max) {
  return Math.min(Math.max(value, min), max);
}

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

function matchViewBoxToAspect(viewBox, viewportAspect, frameWidth, frameHeight) {
  if (
    !viewBox
    || !Number.isFinite(viewBox.width)
    || !Number.isFinite(viewBox.height)
    || viewBox.width <= 0
    || viewBox.height <= 0
    || !Number.isFinite(viewportAspect)
    || viewportAspect <= 0
    || !Number.isFinite(frameWidth)
    || !Number.isFinite(frameHeight)
    || frameWidth <= 0
    || frameHeight <= 0
  ) {
    return viewBox;
  }

  const currentAspect = viewBox.width / viewBox.height;
  if (Math.abs(currentAspect - viewportAspect) < 1e-6) {
    return viewBox;
  }

  let nextWidth = viewBox.width;
  let nextHeight = viewBox.height;

  if (currentAspect < viewportAspect) {
    nextWidth = Math.min(frameWidth, viewBox.height * viewportAspect);
  } else {
    nextHeight = Math.min(frameHeight, viewBox.width / viewportAspect);
  }

  const centerX = viewBox.x + (viewBox.width / 2);
  const centerY = viewBox.y + (viewBox.height / 2);
  const nextX = clamp(centerX - (nextWidth / 2), 0, Math.max(0, frameWidth - nextWidth));
  const nextY = clamp(centerY - (nextHeight / 2), 0, Math.max(0, frameHeight - nextHeight));

  return {
    x: nextX,
    y: nextY,
    width: nextWidth,
    height: nextHeight,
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

function getViewportGaiaStars(stars, viewBox, maxMagnitude, maxRenderCount) {
  if (!Array.isArray(stars) || stars.length === 0) {
    return [];
  }

  const filtered = stars.filter((star) => {
    if (!Number.isFinite(star?.x_px) || !Number.isFinite(star?.y_px)) {
      return false;
    }

    if (
      star.x_px < viewBox.x
      || star.x_px > (viewBox.x + viewBox.width)
      || star.y_px < viewBox.y
      || star.y_px > (viewBox.y + viewBox.height)
    ) {
      return false;
    }

    if (Number.isFinite(star?.g_mag)) {
      return star.g_mag <= maxMagnitude;
    }

    return true;
  });

  filtered.sort((starA, starB) => {
    const magA = Number.isFinite(starA?.g_mag) ? starA.g_mag : Number.POSITIVE_INFINITY;
    const magB = Number.isFinite(starB?.g_mag) ? starB.g_mag : Number.POSITIVE_INFINITY;
    return magA - magB;
  });

  return filtered.slice(0, maxRenderCount);
}

function DashboardMainPage() {
  const [runId, setRunId] = useState('');
  const [runStatus, setRunStatus] = useState('No run selected');
  const [runError, setRunError] = useState('');
  const [result, setResult] = useState(null);
  const [previewError, setPreviewError] = useState('');
  const [actionError, setActionError] = useState('');
  const [selectedCandidateId, setSelectedCandidateId] = useState('');
  const [selectedGaiaStarId, setSelectedGaiaStarId] = useState('');
  const [gaiaMagnitudeLimit, setGaiaMagnitudeLimit] = useState(15.5);
  const [showGaiaOverlays, setShowGaiaOverlays] = useState(true);
  const [gaiaCacheRevision, setGaiaCacheRevision] = useState(0);
  const [reportExportState, setReportExportState] = useState('idle');
  const [manualViewBox, setManualViewBox] = useState(null);
  const [previewStretchMode, setPreviewStretchMode] = useState('linear_zscale');
  const [previewColormap, setPreviewColormap] = useState('gray');
  const [previewGamma, setPreviewGamma] = useState(1);
  const [activeDashboardView, setActiveDashboardView] = useState('image');
  const [runSequence, setRunSequence] = useState([]);
  const [isPanningPreview, setIsPanningPreview] = useState(false);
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
  const panStateRef = useRef({
    active: false,
    pending: false,
    startX: 0,
    startY: 0,
    originalViewBox: null,
  });
  const cursorDebounceTimerRef = useRef(null);
  const cursorRequestSeqRef = useRef(0);
  const gaiaRunCacheRef = useRef(new Map());
  const previewSvgRef = useRef(null);
  const [previewViewportAspect, setPreviewViewportAspect] = useState(null);

  const cacheGaiaStarsForRun = (candidateRunId, starsPayload) => {
    if (!candidateRunId || !Array.isArray(starsPayload)) {
      return;
    }

    const previousStars = gaiaRunCacheRef.current.get(candidateRunId);
    if (previousStars && previousStars.length === starsPayload.length) {
      return;
    }

    gaiaRunCacheRef.current.set(candidateRunId, starsPayload);
    setGaiaCacheRevision((previous) => previous + 1);
  };

  useEffect(() => {
    let isCancelled = false;

    const loadRuns = async () => {
      try {
        const runsPayload = await getPipelineRuns();
        if (isCancelled) {
          return;
        }

        const runs = Array.isArray(runsPayload?.runs) ? runsPayload.runs : [];
        setRunSequence(runs);

        runs.forEach((run) => {
          const cachedStars = run?.result?.gaia_dr3?.stars_overlay;
          if (Array.isArray(cachedStars) && cachedStars.length > 0) {
            cacheGaiaStarsForRun(run.run_id, cachedStars);
          }
        });

        if (!runId && runs.length > 0) {
          const latestRunIdFromStorage = localStorage.getItem('spotdebris_latest_run_id');
          const fallbackRunId = latestRunIdFromStorage
            && runs.some((run) => run.run_id === latestRunIdFromStorage)
            ? latestRunIdFromStorage
            : runs[0].run_id;

          setRunId(fallbackRunId);
          localStorage.setItem('spotdebris_latest_run_id', fallbackRunId);
        }
      } catch {
        if (!isCancelled && !runId) {
          setRunStatus('No run selected');
        }
      }
    };

    loadRuns();
    const refreshIntervalId = window.setInterval(loadRuns, 15000);

    return () => {
      isCancelled = true;
      window.clearInterval(refreshIntervalId);
    };
  }, [runId]);

  useEffect(() => {
    if (!runId) {
      setRunStatus('No run selected');
      setResult(null);
      return;
    }

    let timerId;
    let isCancelled = false;

    const fetchRun = async () => {
      try {
        const run = await getPipelineRun(runId);
        if (isCancelled) {
          return;
        }

        setRunStatus(run.status || 'unknown');
        setRunError(run.error || '');
        setPreviewError('');
        setActionError('');

        if (run.status === 'completed' || run.status === 'failed') {
          const runResult = await getPipelineResult(runId);
          if (isCancelled) {
            return;
          }
          setResult(runResult.result);

          const completedRunStars = runResult?.result?.gaia_dr3?.stars_overlay;
          if (Array.isArray(completedRunStars) && completedRunStars.length > 0) {
            cacheGaiaStarsForRun(runId, completedRunStars);
          }
          return;
        }

        timerId = window.setTimeout(fetchRun, 2000);
      } catch {
        if (!isCancelled) {
          setRunError('Failed to fetch run details from backend.');
        }
      }
    };

    fetchRun();

    return () => {
      isCancelled = true;
      if (timerId) {
        window.clearTimeout(timerId);
      }
    };
  }, [runId]);

  useEffect(() => {
    if (!selectedCandidateId) {
      return;
    }

    const candidates = result?.astride?.candidates ?? [];
    const selectedStillExists = candidates.some(
      (candidate) => candidate.candidate_id === selectedCandidateId,
    );

    if (!selectedStillExists) {
      setSelectedCandidateId('');
    }
  }, [result?.astride?.candidates, selectedCandidateId]);

  useEffect(() => {
    setSelectedGaiaStarId('');
  }, [runId, gaiaCacheRevision]);

  useEffect(() => {
    setPreviewStretchMode('linear_zscale');
    setPreviewColormap('gray');
    setPreviewGamma(1);
    setShowGaiaOverlays(true);
  }, [runId]);

  useEffect(() => {
    const backendGaiaLimit = Number.isFinite(result?.gaia_dr3?.magnitude_limit_g)
      ? result.gaia_dr3.magnitude_limit_g
      : 15.5;
    setGaiaMagnitudeLimit(backendGaiaLimit);
  }, [result?.gaia_dr3?.magnitude_limit_g]);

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

      if (
        (classification === 'rejected' || classification === 'confirmed')
        && selectedCandidateId === candidateId
      ) {
        setSelectedCandidateId('');
      }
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
  const gaiaMagLimit = result?.gaia_dr3?.magnitude_limit_g ?? '-';
  const gaiaRowLimit = result?.gaia_dr3?.row_limit ?? '-';
  const frameShape = result?.fits?.shape ?? [];
  const frameWidth = frameShape.length >= 2 ? frameShape[1] : null;
  const frameHeight = frameShape.length >= 2 ? frameShape[0] : null;
  const basePreviewViewBox = (frameWidth && frameHeight)
    ? buildFocusedViewBox(selectedCandidate, frameWidth, frameHeight)
    : '';
  const activePreviewViewBox = manualViewBox || basePreviewViewBox;
  const baseRunStars = gaiaRunCacheRef.current.get(runId)
    || (Array.isArray(result?.gaia_dr3?.stars_overlay) ? result.gaia_dr3.stars_overlay : []);
  const activePreviewViewBoxParsedRaw = parseViewBox(activePreviewViewBox, frameWidth, frameHeight);
  const effectivePreviewViewBoxParsed = useMemo(() => {
    const fallbackAspect = Number.isFinite(frameWidth) && Number.isFinite(frameHeight) && frameHeight > 0
      ? (frameWidth / frameHeight)
      : null;
    const targetAspect = previewViewportAspect || fallbackAspect;

    return matchViewBoxToAspect(
      activePreviewViewBoxParsedRaw,
      targetAspect,
      frameWidth,
      frameHeight,
    );
  }, [activePreviewViewBoxParsedRaw, previewViewportAspect, frameWidth, frameHeight]);
  const effectivePreviewViewBox = `${effectivePreviewViewBoxParsed.x} ${effectivePreviewViewBoxParsed.y} ${effectivePreviewViewBoxParsed.width} ${effectivePreviewViewBoxParsed.height}`;
  const gaiaVisibleStars = useMemo(() => {
    if (!Number.isFinite(frameWidth) || !Number.isFinite(frameHeight)) {
      return [];
    }

    return getViewportGaiaStars(
      baseRunStars,
      effectivePreviewViewBoxParsed,
      gaiaMagnitudeLimit,
      GAIA_RENDER_STAR_LIMIT,
    );
  }, [
    baseRunStars,
    effectivePreviewViewBoxParsed,
    frameWidth,
    frameHeight,
    gaiaMagnitudeLimit,
    gaiaCacheRevision,
  ]);
  const selectedGaiaStar = baseRunStars.find((star) => star.star_id === selectedGaiaStarId) || null;
  const isProcessing = runStatus === 'running' || runStatus === 'queued';
  const hasPreview = runStatus === 'completed' && runId;
  const runSequenceChronological = [...runSequence].reverse();
  const activeRunSequenceIndex = runSequenceChronological.findIndex(
    (run) => run.run_id === runId,
  );
  const canGoToPreviousSequence = activeRunSequenceIndex > 0;
  const canGoToNextSequence = (
    activeRunSequenceIndex >= 0
    && activeRunSequenceIndex < runSequenceChronological.length - 1
  );
  const hasRunSequenceNavigation = runSequenceChronological.length > 1;
  const previewUrl = hasPreview
    ? getPipelinePreviewUrl(runId, previewStretchMode, previewColormap, 1)
    : '';
  const previewGammaExponent = Number.isFinite(previewGamma) && previewGamma > 0
    ? (1 / previewGamma)
    : 1;
  const previewGammaFilterId = 'previewGammaFilter';
  const fovWidthDeg = result?.fits?.fov_width_deg;
  const fovHeightDeg = result?.fits?.fov_height_deg;
  const storedFitsBasename = typeof result?.fits?.file === 'string'
    ? result.fits.file.split(/[\\/]/).pop()
    : null;
  const normalizedStoredFitsFilename = typeof storedFitsBasename === 'string'
    ? (storedFitsBasename.match(/^run-[a-f0-9]{12}_(.+)$/i)?.[1] || storedFitsBasename)
    : null;
  const loadedFitsFilename = result?.fits?.source_filename
    || normalizedStoredFitsFilename;
  const sensorDisplayName = result?.fits?.sensor_display_name;
  const shouldShowFitsSensorSummary = runStatus === 'completed' && Boolean(result?.gaia_dr3);
  const fitsSensorSummary = loadedFitsFilename
    ? (sensorDisplayName
      ? `${loadedFitsFilename} was captured with ${sensorDisplayName}.`
      : `${loadedFitsFilename} has no telescope/sensor name.`)
    : 'FITS source metadata unavailable.';
  const viewBoxDerivedFovWidthDeg = (
    Number.isFinite(fovWidthDeg)
    && Number.isFinite(frameWidth)
    && Number.isFinite(effectivePreviewViewBoxParsed.width)
  )
    ? (fovWidthDeg * (effectivePreviewViewBoxParsed.width / frameWidth))
    : null;
  const viewBoxDerivedFovHeightDeg = (
    Number.isFinite(fovHeightDeg)
    && Number.isFinite(frameHeight)
    && Number.isFinite(effectivePreviewViewBoxParsed.height)
  )
    ? (fovHeightDeg * (effectivePreviewViewBoxParsed.height / frameHeight))
    : null;
  const raLabel = Number.isFinite(cursorTelemetry.raDeg)
    ? formatRaDegToHms(cursorTelemetry.raDeg)
    : '--';
  const decLabel = Number.isFinite(cursorTelemetry.decDeg)
    ? formatDecDegToDms(cursorTelemetry.decDeg)
    : '--';
  const selectedGaiaRaLabel = Number.isFinite(selectedGaiaStar?.ra_deg)
    ? formatRaDegToHms(selectedGaiaStar.ra_deg)
    : '--';
  const selectedGaiaDecLabel = Number.isFinite(selectedGaiaStar?.dec_deg)
    ? formatDecDegToDms(selectedGaiaStar.dec_deg)
    : '--';
  const liveViewportFovLabel = Number.isFinite(viewBoxDerivedFovWidthDeg)
    && Number.isFinite(viewBoxDerivedFovHeightDeg)
    ? `${viewBoxDerivedFovWidthDeg.toFixed(3)} x ${viewBoxDerivedFovHeightDeg.toFixed(3)} deg`
    : 'FOV unavailable';
  const gaiaViewportFovLabel = liveViewportFovLabel;
  const fovLabel = liveViewportFovLabel;
  const fitsWarnings = Array.isArray(result?.fits?.warnings)
    ? result.fits.warnings
    : [];
  const pipelineGaiaWarnings = Array.isArray(result?.gaia_dr3?.warnings)
    ? result.gaia_dr3.warnings
    : [];

  useEffect(() => {
    setManualViewBox(null);
  }, [basePreviewViewBox]);

  useEffect(() => {
    const svg = previewSvgRef.current;
    if (!svg) {
      return undefined;
    }

    const updateViewportAspect = () => {
      const rect = svg.getBoundingClientRect();
      if (rect.width > 0 && rect.height > 0) {
        setPreviewViewportAspect(rect.width / rect.height);
      }
    };

    updateViewportAspect();

    const resizeObserver = new ResizeObserver(() => {
      updateViewportAspect();
    });

    resizeObserver.observe(svg);

    return () => {
      resizeObserver.disconnect();
    };
  }, [hasPreview, activePreviewViewBox]);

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

    const deltaX = event.clientX - panStateRef.current.startX;
    const deltaY = event.clientY - panStateRef.current.startY;

    if (
      panStateRef.current.pending
      && !panStateRef.current.active
      && Math.hypot(deltaX, deltaY) >= 3
    ) {
      panStateRef.current.active = true;
      setIsPanningPreview(true);
    }

    if (panStateRef.current.active && panStateRef.current.originalViewBox) {
      const box = panStateRef.current.originalViewBox;
      const deltaX = event.clientX - panStateRef.current.startX;
      const deltaY = event.clientY - panStateRef.current.startY;
      const scaleX = box.width / rect.width;
      const scaleY = box.height / rect.height;
      const nextX = clamp(box.x - deltaX * scaleX, 0, Math.max(0, frameWidth - box.width));
      const nextY = clamp(box.y - deltaY * scaleY, 0, Math.max(0, frameHeight - box.height));
      setManualViewBox(`${nextX} ${nextY} ${box.width} ${box.height}`);
      return;
    }

    // Keep the telemetry panel in bottom-right by default and move it to the
    // top-right only when cursor gets close to the panel area.
    const shouldMoveOverlayTop = relativeX > 0.7 && relativeY > 0.68;
    setIsCursorOverlayTopRight(shouldMoveOverlayTop);

    const activeViewBox = effectivePreviewViewBoxParsed;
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
    panStateRef.current.active = false;
    panStateRef.current.pending = false;
    setIsPanningPreview(false);
    setIsCursorOverlayTopRight(false);
    setCursorTelemetry((previous) => ({
      ...previous,
      visible: false,
      loading: false,
      error: '',
    }));
  };

  const handlePreviewMouseDown = (event) => {
    if (!hasPreview || !frameWidth || !frameHeight) {
      return;
    }

    // Pan with middle mouse button drag.
    if (event.button !== 1) {
      return;
    }

    event.preventDefault();

    const activeViewBox = effectivePreviewViewBoxParsed;
    panStateRef.current = {
      active: false,
      pending: true,
      startX: event.clientX,
      startY: event.clientY,
      originalViewBox: activeViewBox,
    };
  };

  const handlePreviewMouseUp = () => {
    panStateRef.current.active = false;
    panStateRef.current.pending = false;
    setIsPanningPreview(false);
  };

  const handlePreviewBackgroundClick = () => {
    setSelectedCandidateId('');
  };

  const handlePreviewContextMenu = (event) => {
    event.preventDefault();
  };

  const handlePreviewWheel = (event) => {
    if (!hasPreview || !frameWidth || !frameHeight) {
      return;
    }

    event.preventDefault();
    const svgElement = event.currentTarget;
    const rect = svgElement.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) {
      return;
    }

    const activeViewBox = effectivePreviewViewBoxParsed;
    const relativeX = clamp((event.clientX - rect.left) / rect.width, 0, 1);
    const relativeY = clamp((event.clientY - rect.top) / rect.height, 0, 1);
    const zoomFactor = event.deltaY > 0 ? 1.12 : 0.88;

    const newWidth = clamp(activeViewBox.width * zoomFactor, 40, frameWidth);
    const newHeight = clamp(activeViewBox.height * zoomFactor, 40, frameHeight);
    const anchorX = activeViewBox.x + relativeX * activeViewBox.width;
    const anchorY = activeViewBox.y + relativeY * activeViewBox.height;

    let newX = anchorX - relativeX * newWidth;
    let newY = anchorY - relativeY * newHeight;
    newX = clamp(newX, 0, Math.max(0, frameWidth - newWidth));
    newY = clamp(newY, 0, Math.max(0, frameHeight - newHeight));

    setManualViewBox(`${newX} ${newY} ${newWidth} ${newHeight}`);
  };

  const handleResetView = () => {
    setManualViewBox(null);
    setPreviewStretchMode('linear_zscale');
    setPreviewColormap('gray');
    setPreviewGamma(1);
  };

  const handleSequenceNavigation = (step) => {
    if (activeRunSequenceIndex < 0) {
      return;
    }

    const targetIndex = activeRunSequenceIndex + step;
    if (targetIndex < 0 || targetIndex >= runSequenceChronological.length) {
      return;
    }

    const targetRunId = runSequenceChronological[targetIndex].run_id;
    setRunId(targetRunId);
    localStorage.setItem('spotdebris_latest_run_id', targetRunId);
    setSelectedCandidateId('');
    setSelectedGaiaStarId('');
    setManualViewBox(null);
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

  useEffect(() => {
    if (!hasPreview || !runId) {
      return;
    }

    const previewVariants = [
      ['linear_zscale', 'gray'],
      ['linear_zscale', 'heat'],
      ['histeq', 'gray'],
      ['histeq', 'heat'],
    ];

    previewVariants.forEach(([stretchMode, colormapMode]) => {
      const image = new window.Image();
      image.src = getPipelinePreviewUrl(runId, stretchMode, colormapMode, 1);
    });
  }, [hasPreview, runId]);

  return (
    <main className="app-page">
      <div className="dashboard-main-layout">
        <div className="dashboard-header-row">
          <div className="dashboard-header-left">
            <img alt="SpotDebris logo" className="dashboard-header-logo" src={appLogo} />
          </div>
          <Link className="history-button" to="/dashboard/history">History</Link>
        </div>

        <div className="dashboard-view-switcher" role="tablist" aria-label="Dashboard views">
          <button
            aria-selected={activeDashboardView === 'image'}
            className={`dashboard-view-button ${activeDashboardView === 'image' ? 'dashboard-view-button-active' : ''}`}
            onClick={() => setActiveDashboardView('image')}
            role="tab"
            type="button"
          >
            Overview
          </button>
          <button
            aria-selected={activeDashboardView === 'candidates'}
            className={`dashboard-view-button ${activeDashboardView === 'candidates' ? 'dashboard-view-button-active' : ''}`}
            onClick={() => setActiveDashboardView('candidates')}
            role="tab"
            type="button"
          >
            Candidates
          </button>
          <button
            aria-selected={activeDashboardView === 'summary'}
            className={`dashboard-view-button ${activeDashboardView === 'summary' ? 'dashboard-view-button-active' : ''}`}
            onClick={() => setActiveDashboardView('summary')}
            role="tab"
            type="button"
          >
            Summary
          </button>
        </div>

        <section className={`dashboard-grid dashboard-grid-${activeDashboardView}`}>
          {activeDashboardView !== 'summary' && (
          <article className="panel panel-large">
            <h2>Frame analysis</h2>
            {hasRunSequenceNavigation && (
              <div className="candidate-actions-row">
                <button
                  className="candidate-action-button candidate-action-secondary"
                  disabled={!canGoToPreviousSequence}
                  onClick={() => handleSequenceNavigation(-1)}
                  type="button"
                >
                  Previous Image
                </button>
                <button
                  className="candidate-action-button candidate-action-secondary"
                  disabled={!canGoToNextSequence}
                  onClick={() => handleSequenceNavigation(1)}
                  type="button"
                >
                  Next Image
                </button>
                <span className="tilt-hint">
                  Sequence: {activeRunSequenceIndex >= 0 ? activeRunSequenceIndex + 1 : '-'} /
                  {' '}
                  {runSequenceChronological.length || '-'}
                </span>
              </div>
            )}
            {shouldShowFitsSensorSummary && <p>{fitsSensorSummary}</p>}
            <div className="sky-preview-shell">
              {hasPreview && frameWidth && frameHeight ? (
                <>
                  <svg
                    className="sky-preview-svg"
                    onClick={handlePreviewBackgroundClick}
                    onContextMenu={handlePreviewContextMenu}
                    onMouseLeave={handlePreviewMouseLeave}
                    onMouseDown={handlePreviewMouseDown}
                    onMouseMove={handlePreviewMouseMove}
                    onMouseUp={handlePreviewMouseUp}
                    onWheel={handlePreviewWheel}
                    preserveAspectRatio="xMidYMid meet"
                    ref={previewSvgRef}
                    viewBox={effectivePreviewViewBox}
                  >
                    <defs>
                      <filter id={previewGammaFilterId}>
                        <feComponentTransfer>
                          <feFuncR amplitude="1" exponent={previewGammaExponent} offset="0" type="gamma" />
                          <feFuncG amplitude="1" exponent={previewGammaExponent} offset="0" type="gamma" />
                          <feFuncB amplitude="1" exponent={previewGammaExponent} offset="0" type="gamma" />
                        </feComponentTransfer>
                      </filter>
                    </defs>
                    <image
                      filter={`url(#${previewGammaFilterId})`}
                      height={frameHeight}
                      href={previewUrl}
                      width={frameWidth}
                      x="0"
                      y="0"
                    />
                    {!isPanningPreview && showGaiaOverlays && gaiaVisibleStars.map((star) => (
                      <circle
                        key={star.star_id}
                        className={`overlay-star ${selectedGaiaStarId === star.star_id ? 'overlay-star-selected' : ''}`}
                        cx={star.x_px}
                        cy={star.y_px}
                        onClick={(event) => {
                          event.stopPropagation();
                          setSelectedGaiaStarId(star.star_id);
                        }}
                        r="4.8"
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
                          onClick={(event) => {
                            event.stopPropagation();
                            setSelectedCandidateId(candidate.candidate_id);
                          }}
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
            {hasPreview && (
              <div className="sky-view-controls">
                <button
                  className="candidate-action-button"
                  onClick={handleResetView}
                  type="button"
                >
                  Reset View
                </button>
                <label className="tilt-control" htmlFor="previewStretchMode">
                  Display stretch
                  <select
                    id="previewStretchMode"
                    onChange={(event) => setPreviewStretchMode(event.target.value)}
                    value={previewStretchMode}
                  >
                    <option value="linear_zscale">Linear + zscale</option>
                    <option value="histeq">Histogram equalize</option>
                  </select>
                </label>
                <label className="tilt-control" htmlFor="previewColormap">
                  Colormap
                  <select
                    id="previewColormap"
                    onChange={(event) => setPreviewColormap(event.target.value)}
                    value={previewColormap}
                  >
                    <option value="gray">Gray</option>
                    <option value="heat">Heat</option>
                  </select>
                </label>
                <label className="tilt-control" htmlFor="previewGamma">
                  Gamma ({previewGamma.toFixed(2)})
                  <input
                    id="previewGamma"
                    max={PREVIEW_GAMMA_MAX}
                    min={PREVIEW_GAMMA_MIN}
                    onChange={(event) => setPreviewGamma(Number(event.target.value))}
                    step="0.01"
                    type="range"
                    value={previewGamma}
                  />
                </label>
                <button
                  aria-pressed={showGaiaOverlays}
                  className="candidate-action-button"
                  onClick={() => setShowGaiaOverlays((previous) => !previous)}
                  type="button"
                >
                  {showGaiaOverlays ? 'Hide Gaia stars' : 'Show Gaia stars'}
                </button>
                <span className="tilt-hint">Zoom: mouse wheel | Pan: middle-button drag</span>
              </div>
            )}
            {fitsWarnings.length > 0 && (
              <div className="run-warning-panel">
                {fitsWarnings.map((warning) => (
                  <p className="run-warning-text" key={warning}>Warning: {warning}</p>
                ))}
              </div>
            )}
            <p className="run-status-text">Run status: {runStatus}</p>
            {isProcessing && (
              <p className="run-processing">Processing pipeline...</p>
            )}
            {!isProcessing && pipelineGaiaWarnings.length > 0 && (
              <div>
                {pipelineGaiaWarnings.map((warning) => (
                  <p key={warning}>Warning: {warning}</p>
                ))}
              </div>
            )}
            {runError && <p>Run error: {runError}</p>}
            {previewError && <p>Preview error: {previewError}</p>}
            {actionError && <p>Action error: {actionError}</p>}
          </article>
          )}

          {(activeDashboardView === 'image' || activeDashboardView === 'candidates' || activeDashboardView === 'summary') && (
          <article className="panel panel-small">
            <h2>Detection analysis</h2>
            <p>ASTRiDE candidates: {streakCandidates}</p>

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

                      {activeDashboardView !== 'summary' && (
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
                      )}
                    </li>
                  );
                })}
              </ul>
            )}
          </article>
          )}

          {activeDashboardView !== 'candidates' && (
          <article className="panel panel-small">
            <h2>Astrometric properties</h2>
            <p>Gaia DR3 stars in FOV: {gaiaStars}</p>
            <p>Gaia DR3 raw stars (before mag filter): {gaiaRawStars}</p>
            <p>Gaia stars rendered in viewport: {gaiaVisibleStars.length}</p>
            <p>Gaia query magnitude limit (run): {gaiaMagLimit}</p>
            <p>Gaia query row limit: {gaiaRowLimit}</p>
            <p>Gaia dynamic viewport FOV: {gaiaViewportFovLabel}</p>

            <div className="gaia-controls-panel">
              <label className="tilt-control" htmlFor="gaiaMagnitudeLimit">
                Gaia magnitude limit (max G mag: {gaiaMagnitudeLimit.toFixed(1)})
                <input
                  disabled={activeDashboardView === 'summary'}
                  id="gaiaMagnitudeLimit"
                  max={Number.isFinite(gaiaMagLimit) ? gaiaMagLimit : 16.5}
                  min={GAIA_QUERY_MAG_MIN}
                  onChange={(event) => setGaiaMagnitudeLimit(Number(event.target.value))}
                  step="0.1"
                  type="range"
                  value={gaiaMagnitudeLimit}
                />
              </label>

            </div>

            {gaiaVisibleStars.length >= GAIA_RENDER_STAR_LIMIT && (
              <p>Rendering capped at {GAIA_RENDER_STAR_LIMIT} brightest Gaia stars for performance.</p>
            )}

            <div className="gaia-star-panel">
              <h3>Selected Gaia Star</h3>
              {selectedGaiaStar ? (
                <>
                  <p>ID: {selectedGaiaStar.source_id ? `Gaia DR3 ${selectedGaiaStar.source_id}` : (selectedGaiaStar.star_id || '-')}</p>
                  <p>Magnitude (G): {Number.isFinite(selectedGaiaStar.g_mag) ? selectedGaiaStar.g_mag.toFixed(3) : '-'}</p>
                  <p>Pixel position: {selectedGaiaStar.x_px?.toFixed(1)} / {selectedGaiaStar.y_px?.toFixed(1)}</p>
                  <p>RA / DEC: {selectedGaiaRaLabel} / {selectedGaiaDecLabel}</p>
                </>
              ) : (
                <p>Click a yellow Gaia overlay star to inspect its metadata.</p>
              )}
            </div>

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
          )}
        </section>
      </div>
    </main>
  );
}

export default DashboardMainPage;
