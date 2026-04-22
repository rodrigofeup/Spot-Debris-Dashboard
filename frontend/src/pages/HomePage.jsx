import { useState } from 'react';
import { useNavigate } from 'react-router-dom';

import FitsUploadCard from '../components/FitsUploadCard';
import appLogo from '../assets/spotdebris-logo.svg';
import { clearPipelineRuns, uploadFitsFile } from '../services/api';
import '../styles/home.css';

function isFitsExtension(filename) {
  return filename.toLowerCase().endsWith('.fits');
}

function HomePage() {
  const [isLoading, setIsLoading] = useState(false);
  const [errorMessage, setErrorMessage] = useState('');
  const [selectedFileName, setSelectedFileName] = useState('');
  const navigate = useNavigate();

  const handleFileSelection = async (files) => {
    setErrorMessage('');

    if (!Array.isArray(files) || files.length === 0) {
      setSelectedFileName('');
      setErrorMessage('Please select at least one .fits file.');
      return;
    }

    const invalidFiles = files.filter((file) => !isFitsExtension(file.name));
    if (invalidFiles.length > 0) {
      setSelectedFileName('');
      setErrorMessage('Invalid file type detected. Please upload only .fits files.');
      return;
    }

    const selectionLabel = files.length === 1
      ? files[0].name
      : `${files.length} files selected`;

    try {
      setSelectedFileName(selectionLabel);
      setIsLoading(true);

      await clearPipelineRuns();
      localStorage.removeItem('spotdebris_latest_run_id');

      let firstRunId = null;
      for (const file of files) {
        // eslint-disable-next-line no-await-in-loop
        const result = await uploadFitsFile(file);
        if (!firstRunId && result?.run_id) {
          firstRunId = result.run_id;
        }
      }

      if (firstRunId) {
        localStorage.setItem('spotdebris_latest_run_id', firstRunId);
      }

      navigate('/dashboard/main');
    } catch (error) {
      setErrorMessage(
        error?.response?.data?.detail
          || 'Upload failed. Check backend service and try again.',
      );
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <main className="app-page">
      <div className="home-layout">
        <div className="home-brand-block">
          <img alt="SpotDebris logo" className="home-app-logo" src={appLogo} />
          <h1 className="upload-title">Import Telescope Images</h1>
          <p className="upload-subtitle">
            Upload a sequence of frames to initialize the dashboard.
          </p>
        </div>

        <FitsUploadCard
          onFilesSelected={handleFileSelection}
          isLoading={isLoading}
          errorMessage={errorMessage}
          selectedFileName={selectedFileName}
        />
      </div>
    </main>
  );
}

export default HomePage;
