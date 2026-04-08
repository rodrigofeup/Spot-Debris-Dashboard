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

  const historyRows = runs.flatMap((run) => {
    const candidates = run?.result?.astride?.candidates || [];

    if (candidates.length === 0) {
      return [
        {
          rowId: `${run.run_id}-base`,
          runId: run.run_id,
          preview: run.filename,
          timestamp: run.created_at,
          classification: '-',
          accuracy: '-',
          coordinates: '-',
          status: run.status,
          action: run.error ? 'failed' : 'ready',
        },
      ];
    }

    return candidates.map((candidate) => {
      const score = Number.isFinite(candidate.detection_score)
        ? candidate.detection_score.toFixed(3)
        : '-';

      const hasCoordinates = Number.isFinite(candidate.center_ra_deg)
        && Number.isFinite(candidate.center_dec_deg);

      const coordinates = hasCoordinates
        ? `${candidate.center_ra_deg.toFixed(6)} / ${candidate.center_dec_deg.toFixed(6)}`
        : '-';

      return {
        rowId: `${run.run_id}-${candidate.candidate_id}`,
        runId: run.run_id,
        preview: `${run.filename} (${candidate.candidate_id})`,
        timestamp: run.created_at,
        classification: candidate.classification || 'pending',
        accuracy: score,
        coordinates,
        status: run.status,
        action: candidate.classification || 'pending',
      };
    });
  });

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
              {historyRows.map((item) => (
                <tr key={item.rowId}>
                  <td>{item.runId}</td>
                  <td>{item.preview}</td>
                  <td>{item.timestamp}</td>
                  <td>{item.classification}</td>
                  <td>{item.accuracy}</td>
                  <td>{item.coordinates}</td>
                  <td>{item.status}</td>
                  <td>{item.action}</td>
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
