import PropTypes from 'prop-types';

function BrowserShell({ currentPath, children }) {
  return (
    <div className="browser-shell">
      <header className="browser-topbar">
        <div className="browser-icons">
          <span aria-hidden="true">◀</span>
          <span aria-hidden="true">▶</span>
          <span aria-hidden="true">↻</span>
        </div>
        <div className="address-bar">
          <span className="lock-icon" aria-hidden="true">🔒</span>
          <span className="address-text">https://spotdebris.local{currentPath}</span>
        </div>
        <div className="avatar">R</div>
      </header>
      <main className="page-surface">{children}</main>
    </div>
  );
}

BrowserShell.propTypes = {
  currentPath: PropTypes.string.isRequired,
  children: PropTypes.node.isRequired,
};

export default BrowserShell;
