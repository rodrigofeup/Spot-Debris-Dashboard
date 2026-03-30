import { useState } from 'react';
import { useNavigate } from 'react-router-dom';

import FitsUploadCard from '../components/FitsUploadCard';
import { uploadFitsFile } from '../services/api';
import '../styles/home.css';

function isFitsExtension(filename) {
  return filename.toLowerCase().endsWith('.fits');
}

function HomePage() {
  const [isLoading, setIsLoading] = useState(false);
  const [errorMessage, setErrorMessage] = useState('');
  const [selectedFileName, setSelectedFileName] = useState('');
  const navigate = useNavigate();

  const handleFileSelection = async (file) => {
    setErrorMessage('');

    if (!isFitsExtension(file.name)) {
      setSelectedFileName('');
      setErrorMessage('Invalid file type. Please upload a .fits file.');
      return;
    }

    try {
      setSelectedFileName(file.name);
      setIsLoading(true);
      const result = await uploadFitsFile(file);
      if (result.run_id) {
        localStorage.setItem('spotdebris_latest_run_id', result.run_id);
      }
      navigate(result.redirect_to || '/dashboard/main');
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
        <FitsUploadCard
          onFileSelected={handleFileSelection}
          isLoading={isLoading}
          errorMessage={errorMessage}
          selectedFileName={selectedFileName}
        />
      </div>
    </main>
  );
}

export default HomePage;
