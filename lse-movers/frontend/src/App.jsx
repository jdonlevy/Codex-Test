import React, { useEffect, useMemo, useState } from "react";

const PAGE_SIZE = 10;

function formatNumber(value) {
  if (value === null || value === undefined) return "–";
  return Number(value).toLocaleString("en-GB", {
    maximumFractionDigits: 2,
  });
}

function formatPercent(value) {
  if (value === null || value === undefined) return "–";
  return `${value > 0 ? "+" : ""}${value.toFixed(2)}%`;
}

export default function App() {
  const [threshold, setThreshold] = useState(10);
  const [page, setPage] = useState(1);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  const totalPages = useMemo(() => {
    if (!data) return 1;
    return Math.max(1, Math.ceil(data.total / data.page_size));
  }, [data]);

  const fetchMovers = async ({ refresh = false, targetPage = 1 } = {}) => {
    setLoading(true);
    setError(null);
    try {
      const params = new URLSearchParams({
        threshold: String(threshold),
        page: String(targetPage),
        page_size: String(PAGE_SIZE),
      });
      if (refresh) {
        params.set("refresh", "true");
      }

      const response = await fetch(`/api/movers?${params.toString()}`);
      if (!response.ok) {
        const message = await response.text();
        throw new Error(message || "Failed to fetch movers");
      }
      const payload = await response.json();
      setData(payload);
      setPage(payload.page);
    } catch (err) {
      setError(err.message || "Unexpected error");
    } finally {
      setLoading(false);
    }
  };

  const handleRefresh = async () => {
    await fetchMovers({ refresh: true, targetPage: 1 });
  };

  useEffect(() => {
    fetchMovers({ refresh: true, targetPage: 1 });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleThresholdChange = (event) => {
    setThreshold(Number(event.target.value));
  };

  const applyThreshold = () => {
    fetchMovers({ refresh: true, targetPage: 1 });
  };

  const goToPage = (nextPage) => {
    fetchMovers({ refresh: false, targetPage: nextPage });
  };

  return (
    <div className="app">
      <header className="hero">
        <div>
          <p className="eyebrow">LSE Movers</p>
          <h1>Stocks moving more than {threshold}%</h1>
          <p className="subhead">
            Uses Marketstack EOD close data for the latest trading day and the
            previous trading day. This approximates “past 24 hours” and is not
            real-time.
          </p>
        </div>
        <div className="controls">
          <label>
            Threshold (%)
            <input
              type="number"
              min="1"
              step="0.5"
              value={threshold}
              onChange={handleThresholdChange}
            />
          </label>
          <button type="button" onClick={applyThreshold} disabled={loading}>
            Apply
          </button>
          <button type="button" onClick={handleRefresh} disabled={loading}>
            Manual Refresh
          </button>
        </div>
      </header>

      <section className="panel">
        {loading && <p className="status">Loading…</p>}
        {error && <p className="status error">{error}</p>}
        {!loading && data && (
          <>
            <div className="meta">
              <span>
                As of {data.as_of ? new Date(data.as_of).toLocaleString() : "–"}
              </span>
              <span>
                Latest: {data.latest_date || "–"} | Previous: {data.previous_date || "–"}
              </span>
              <span>
                Symbols: {data.symbols_used ?? "–"} / {data.universe_size ?? "–"}
              </span>
              <span>
                Results: {data.total} | Page {data.page} of {totalPages}
              </span>
            </div>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Symbol</th>
                    <th>Name</th>
                    <th>Prev Close</th>
                    <th>Latest Close</th>
                    <th>Change</th>
                  </tr>
                </thead>
                <tbody>
                  {data.items.map((row) => (
                    <tr key={row.symbol}>
                      <td>{row.symbol}</td>
                      <td>{row.name || "–"}</td>
                      <td>{formatNumber(row.previous_close)}</td>
                      <td>{formatNumber(row.latest_close)}</td>
                      <td className={row.change_pct > 0 ? "pos" : "neg"}>
                        {formatPercent(row.change_pct)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="pagination">
              <button
                type="button"
                onClick={() => goToPage(Math.max(1, page - 1))}
                disabled={page === 1 || loading}
              >
                Previous
              </button>
              <button
                type="button"
                onClick={() => goToPage(Math.min(totalPages, page + 1))}
                disabled={page === totalPages || loading}
              >
                Next
              </button>
            </div>
          </>
        )}
      </section>
    </div>
  );
}
