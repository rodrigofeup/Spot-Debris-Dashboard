import { Link } from 'react-router-dom';

import '../styles/dashboard-history.css';

const MOCK_HISTORY = [
  {
    id: 'run-001',
    filename: 'frame_sequence_001.fits',
    uploadedAt: '2026-03-23 18:00',
    status: 'Prototype stored',
  },
  {
    id: 'run-002',
    filename: 'frame_sequence_002.fits',
    uploadedAt: '2026-03-23 18:14',
    status: 'Prototype stored',
  },
];

function DashboardHistoryPage() {
  return (
    <main className="app-page">
      <div className="dashboard-history-layout">
        <div className="dashboard-header-row">
          <h1>Detection History</h1>
          <Link className="back-button" to="/dashboard/main">Back to Dashboard</Link>
        </div>

        <section className="history-table-wrapper">
          <table className="history-table">
            <thead>
              <tr>
                <th>ID</th>
                <th>Preview</th>
                <th>Timestamp (UTC)</th>
                <th>Classification</th>
                <th>Accuracy</th>
                <th>Right Ascension / Declination</th>
                <th>Status</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {MOCK_HISTORY.map((item) => (
                <tr key={item.id}>
                  <td>{item.id}</td>
                  <td>{item.filename}</td>
                  <td>{item.uploadedAt}</td>
                  <td>{item.status}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      </div>
    </main>
  );
}

export default DashboardHistoryPage;
