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

export async function getPipelineRun(runId) {
  const response = await apiClient.get(`/api/v1/runs/${runId}`);
  return response.data;
}

export async function getPipelineResult(runId) {
  const response = await apiClient.get(`/api/v1/runs/${runId}/result`);
  return response.data;
}

export function getPipelinePreviewUrl(runId) {
  return `${API_BASE_URL}/api/v1/runs/${runId}/preview`;
}

export default apiClient;
