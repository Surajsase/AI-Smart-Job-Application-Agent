"use client";

import { useState, useEffect, useRef } from "react";
import { fetchWithAuth } from "@/lib/api";

export default function ApplicationsPage() {
  const [config, setConfig] = useState({ match_threshold: 60, max_applications: 10, headless: true });
  const [running, setRunning] = useState(false);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [logs, setLogs] = useState<string[]>([]);
  const ws = useRef<WebSocket | null>(null);

  const startAutoApply = async () => {
    try {
      const res = await fetchWithAuth("/applications/auto-apply", {
        method: "POST",
        body: JSON.stringify({
          ...config,
          portals: ["naukri", "linkedin"]
        })
      });
      const data = await res.json();
      setSessionId(data.session_id);
      setRunning(true);
      setLogs(["Auto-Apply task dispatched to Celery! Waiting for worker..."]);
      
      // Connect WebSocket
      ws.current = new WebSocket(`ws://localhost:8000/ws/auto-apply/${data.session_id}`);
      ws.current.onmessage = (event) => {
        setLogs(prev => [...prev, event.data]);
      };
    } catch (err) {
      console.error(err);
      alert("Failed to start Auto-Apply");
    }
  };

  const stopAutoApply = async () => {
    if (!sessionId) return;
    try {
      await fetchWithAuth(`/applications/auto-apply/stop?session_id=${sessionId}`, { method: "POST" });
      setRunning(false);
      setLogs(prev => [...prev, "Sent stop signal."]);
      if (ws.current) ws.current.close();
    } catch (err) {
      console.error(err);
    }
  };

  return (
    <div className="p-8">
      <h1 className="text-3xl font-bold mb-6">Auto-Apply Worker</h1>
      
      <div className="bg-white p-6 rounded-xl shadow-sm border border-gray-100 mb-8 max-w-md">
        <h2 className="text-xl font-semibold mb-4">Configuration</h2>
        <div className="flex flex-col gap-4">
          <label className="flex flex-col text-sm text-gray-700">
            Match Threshold (%)
            <input 
              type="number" 
              value={config.match_threshold} 
              onChange={e => setConfig({...config, match_threshold: parseInt(e.target.value)})}
              className="border p-2 rounded mt-1"
            />
          </label>
          <label className="flex flex-col text-sm text-gray-700">
            Max Applications
            <input 
              type="number" 
              value={config.max_applications} 
              onChange={e => setConfig({...config, max_applications: parseInt(e.target.value)})}
              className="border p-2 rounded mt-1"
            />
          </label>
          <label className="flex items-center gap-2 text-sm text-gray-700">
            <input 
              type="checkbox" 
              checked={config.headless} 
              onChange={e => setConfig({...config, headless: e.target.checked})}
            />
            Run Headless (Background)
          </label>
          
          {running ? (
            <button onClick={stopAutoApply} className="bg-red-500 text-white p-2 rounded hover:bg-red-600 transition">
              Stop Auto-Apply
            </button>
          ) : (
            <button onClick={startAutoApply} className="bg-green-600 text-white p-2 rounded hover:bg-green-700 transition">
              Start Auto-Apply
            </button>
          )}
        </div>
      </div>

      <div className="bg-black text-green-400 p-4 rounded-xl font-mono text-sm h-96 overflow-y-auto">
        <h3 className="text-white mb-2 pb-2 border-b border-gray-700">Live Execution Logs</h3>
        {logs.map((log, i) => (
          <div key={i}>{log}</div>
        ))}
        {logs.length === 0 && <div className="text-gray-500">Waiting to start...</div>}
      </div>
    </div>
  );
}
