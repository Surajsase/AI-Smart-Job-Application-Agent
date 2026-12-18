"use client";

import { useState } from "react";
import { fetchWithAuth } from "@/lib/api";

export default function JobsPage() {
  const [role, setRole] = useState("");
  const [location, setLocation] = useState("");
  const [loading, setLoading] = useState(false);
  const [jobs, setJobs] = useState<any[]>([]);

  const handleSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!role) return;

    setLoading(true);
    try {
      const res = await fetchWithAuth(`/jobs/search?role=${encodeURIComponent(role)}&location=${encodeURIComponent(location)}`);
      const data = await res.json();
      setJobs(data);
    } catch (err) {
      console.error(err);
      alert("Search failed.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="p-8">
      <h1 className="text-3xl font-bold mb-6">Job Matcher</h1>
      
      <div className="bg-white p-6 rounded-xl shadow-sm border border-gray-100 mb-8">
        <form onSubmit={handleSearch} className="flex gap-4">
          <input 
            type="text" 
            placeholder="Role (e.g. Frontend Engineer)" 
            value={role}
            onChange={e => setRole(e.target.value)}
            className="border p-2 rounded flex-1"
            required
          />
          <input 
            type="text" 
            placeholder="Location (e.g. Remote, India)" 
            value={location}
            onChange={e => setLocation(e.target.value)}
            className="border p-2 rounded flex-1"
          />
          <button 
            type="submit" 
            disabled={loading || !role}
            className="bg-primary text-primary-foreground px-6 py-2 rounded hover:bg-blue-600 transition disabled:bg-gray-400"
          >
            {loading ? "Searching..." : "Search & Rank"}
          </button>
        </form>
      </div>

      <div className="flex flex-col gap-4">
        {jobs.map((job, i) => (
          <div key={i} className="bg-white p-6 rounded-xl shadow-sm border border-gray-100 flex flex-col md:flex-row justify-between items-start md:items-center">
            <div>
              <h3 className="text-xl font-semibold text-blue-600 hover:underline">
                <a href={job.link} target="_blank" rel="noreferrer">{job.title}</a>
              </h3>
              <p className="text-gray-600 font-medium">{job.company} • {job.location}</p>
              <div className="mt-2 flex flex-wrap gap-2">
                {job.matched_skills?.slice(0, 5).map((s: string, j: number) => (
                  <span key={j} className="bg-green-100 text-green-800 text-xs px-2 py-1 rounded">{s}</span>
                ))}
              </div>
            </div>
            <div className="mt-4 md:mt-0 text-right">
              <div className="text-2xl font-bold text-primary">{(job.match_score * 100).toFixed(0)}%</div>
              <p className="text-sm text-gray-500">Match Score</p>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
