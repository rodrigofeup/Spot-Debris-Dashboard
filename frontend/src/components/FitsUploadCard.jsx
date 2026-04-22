import PropTypes from 'prop-types';
import { useRef } from 'react';

function FitsUploadCard({
  onFilesSelected,
  isLoading,
  errorMessage,
  selectedFileName,
}) {
  const inputRef = useRef(null);

  const handlePromptClick = () => {
    inputRef.current?.click();
  };

  const handleInputChange = (event) => {
    const selectedFiles = Array.from(event.target.files || []);
    if (selectedFiles.length > 0) {
      onFilesSelected(selectedFiles);
    }

    // Allow selecting the same file(s) again in a later upload action.
    event.target.value = '';
  };

  return (
    <section className="upload-container">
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
        multiple
        onChange={handleInputChange}
        className="hidden-file-input"
      />

      <div className="pipeline-info-panel">
        <div className="pipeline-banner">
          <span className="pipeline-banner-text">ASTRiDE & Gaia DR3 will run automatically after upload.</span>
          <span className="pipeline-info-hoverzone">
            <span className="pipeline-info-trigger">What are ASTRiDE & Gaia DR3 pipelines?</span>
          </span>
          <span className="pipeline-banner-detail">
            ASTRiDE is a streak-detection method that identifies linear moving-object candidates in the .fits frame. Gaia DR3 is the star catalog used to map known stars in the same field, helping separate likely debris tracks from background stars.
          </span>
        </div>
      </div>

      {selectedFileName && !errorMessage && (
        <p className="upload-status success">Selected file: {selectedFileName}</p>
      )}

      {errorMessage && <p className="upload-status error">{errorMessage}</p>}
    </section>
  );
}

FitsUploadCard.propTypes = {
  onFilesSelected: PropTypes.func.isRequired,
  isLoading: PropTypes.bool.isRequired,
  errorMessage: PropTypes.string,
  selectedFileName: PropTypes.string,
};

FitsUploadCard.defaultProps = {
  errorMessage: '',
  selectedFileName: '',
};

export default FitsUploadCard;
