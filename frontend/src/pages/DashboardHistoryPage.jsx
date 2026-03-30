import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';

import { getPipelineRuns } from '../services/api';
import '../styles/dashboard-history.css';

function DashboardHistoryPage() {
  const [runs, setRuns] = useState([]);

  useEffect(() => {
    const fetchRuns = async () => {
      try {
        const data = await getPipelineRuns();
        setRuns(data.runs || []);
      } catch {
        setRuns([]);
      }
    };

    fetchRuns();
  }, []);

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
              {runs.map((item) => (
                <tr key={item.run_id}>
                  <td>{item.run_id}</td>
                  <td>{item.filename}</td>
                  <td>{item.created_at}</td>
                  <td>-</td>
                  <td>-</td>
                  <td>-</td>
                  <td>{item.status}</td>
                  <td>{item.error ? 'failed' : 'ready'}</td>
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
