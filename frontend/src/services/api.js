import axios from 'axios';

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000';

const apiClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: 10000,
});

export async function uploadFitsFile(file) {
  const formData = new FormData();
  formData.append('file', file);

  const response = await apiClient.post('/api/v1/uploads/fits', formData, {
    headers: {
      'Content-Type': 'multipart/form-data',
    },
  });

  return response.data;
}

export async function getPipelineRuns() {
  const response = await apiClient.get('/api/v1/runs');
  return response.data;
}

export async function clearPipelineRuns() {
  const response = await apiClient.delete('/api/v1/runs');
  return response.data;
}

export async function getPipelineRun(runId) {
  const response = await apiClient.get(`/api/v1/runs/${runId}`);
  return response.data;
}

export async function getPipelineResult(runId) {
  const response = await apiClient.get(`/api/v1/runs/${runId}/result`);
  return response.data;
}

export async function getCursorSkyCoordinates(runId, xPx, yPx) {
  const response = await apiClient.get(`/api/v1/runs/${runId}/cursor-coordinates`, {
    params: {
      x_px: xPx,
      y_px: yPx,
    },
  });
  return response.data;
}

export async function getGaiaStarsForViewport(runId, params) {
  const response = await apiClient.get(`/api/v1/runs/${runId}/gaia-stars`, {
    params,
    timeout: 30000,
  });
  return response.data;
}

export async function updateCandidateClassification(runId, candidateId, classification) {
  const response = await apiClient.patch(
    `/api/v1/runs/${runId}/candidates/${candidateId}`,
    { classification },
  );
  return response.data;
}

export async function downloadRunReport(runId, format) {
  const response = await apiClient.get(`/api/v1/runs/${runId}/report`, {
    params: { format },
    responseType: 'blob',
  });

  const reportBlobUrl = window.URL.createObjectURL(response.data);
  const anchor = document.createElement('a');
  anchor.href = reportBlobUrl;
  anchor.download = `spotdebris-report-${runId}.${format}`;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.URL.revokeObjectURL(reportBlobUrl);
}

export function getPipelinePreviewUrl(
  runId,
  stretch = 'linear_zscale',
  colormap = 'gray',
  gamma = 1,
) {
  const params = new URLSearchParams();
  if (stretch && stretch !== 'linear_zscale') {
    params.set('stretch', stretch);
  }
  if (colormap && colormap !== 'gray') {
    params.set('colormap', colormap);
  }
  if (Number.isFinite(gamma) && Math.abs(gamma - 1) > 1e-6) {
    params.set('gamma', gamma.toFixed(3));
  }

  const queryString = params.toString();
  if (!queryString) {
    return `${API_BASE_URL}/api/v1/runs/${runId}/preview`;
  }

  return `${API_BASE_URL}/api/v1/runs/${runId}/preview?${queryString}`;
}

export default apiClient;
