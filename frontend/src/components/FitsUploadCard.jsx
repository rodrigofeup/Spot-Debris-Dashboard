import PropTypes from 'prop-types';
import { useRef } from 'react';

function FitsUploadCard({
  onFileSelected,
  isLoading,
  errorMessage,
  selectedFileName,
}) {
  const inputRef = useRef(null);

  const handlePromptClick = () => {
    inputRef.current?.click();
  };

  const handleInputChange = (event) => {
    const [file] = event.target.files || [];
    if (file) {
      onFileSelected(file);
    }
  };

  return (
    <section className="upload-container">
      <h1 className="upload-title">Import Telescope Images</h1>
      <p className="upload-subtitle">
        Upload a sequence of frames to initialize the dashboard.
      </p>

      <button
        type="button"
        className="dropzone"
        onClick={handlePromptClick}
        disabled={isLoading}
      >
        <span className="dropzone-icon">⬆</span>
        <span className="dropzone-text">
          Drag and drop .FITS files here or click to upload.
        </span>
      </button>

      <input
        ref={inputRef}
        type="file"
        accept=".fits"
        onChange={handleInputChange}
        className="hidden-file-input"
      />

      <div className="pipeline-banner">
        <input type="checkbox" checked readOnly />
        <span>Auto-run pipeline placeholder enabled for next milestones.</span>
      </div>

      {selectedFileName && !errorMessage && (
        <p className="upload-status success">Selected file: {selectedFileName}</p>
      )}

      {errorMessage && <p className="upload-status error">{errorMessage}</p>}
    </section>
  );
}

FitsUploadCard.propTypes = {
  onFileSelected: PropTypes.func.isRequired,
  isLoading: PropTypes.bool.isRequired,
  errorMessage: PropTypes.string,
  selectedFileName: PropTypes.string,
};

FitsUploadCard.defaultProps = {
  errorMessage: '',
  selectedFileName: '',
};

export default FitsUploadCard;
