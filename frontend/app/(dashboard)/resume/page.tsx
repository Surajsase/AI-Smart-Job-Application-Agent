"use client";

import { useState } from "react";
import { fetchWithAuth } from "@/lib/api";

export default function ResumePage() {
  const [file, setFile] = useState<File | null>(null);
  const [targetRole, setTargetRole] = useState("");
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<any>(null);

  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!file) return;

    setLoading(true);
    const formData = new FormData();
    formData.append("file", file);
    if (targetRole) formData.append("target_role", targetRole);

    try {
      const res = await fetchWithAuth("/resume/upload", {
        method: "POST",
        body: formData,
      });
      const data = await res.json();
      setResult(data);
    } catch (err) {
      console.error(err);
      alert("Failed to upload resume.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="p-8">
      <h1 className="text-3xl font-bold mb-6">Resume Analysis</h1>
      
      <div className="bg-white p-6 rounded-xl shadow-sm border border-gray-100 mb-8 max-w-2xl">
        <h2 className="text-xl font-semibold mb-4">Upload Resume</h2>
        <form onSubmit={handleUpload} className="flex flex-col gap-4">
          <input 
            type="file" 
            accept=".pdf,.docx" 
            onChange={e => setFile(e.target.files?.[0] || null)}
            className="border p-2 rounded"
          />
          <input 
            type="text" 
            placeholder="Target Role (optional)" 
            value={targetRole}
            onChange={e => setTargetRole(e.target.value)}
            className="border p-2 rounded"
          />
          <button 
            type="submit" 
            disabled={loading || !file}
            className="bg-primary text-primary-foreground p-2 rounded hover:bg-blue-600 transition disabled:bg-gray-400"
          >
            {loading ? "Analyzing via LLM..." : "Upload & Analyze"}
          </button>
        </form>
      </div>

      {result && (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
          <div className="bg-white p-6 rounded-xl shadow-sm border border-gray-100">
            <h3 className="text-lg font-semibold text-gray-700 mb-4">Extracted Profile</h3>
            <pre className="bg-gray-50 p-4 rounded text-sm overflow-auto max-h-96">
              {JSON.stringify(result.profile, null, 2)}
            </pre>
          </div>
          <div className="bg-white p-6 rounded-xl shadow-sm border border-gray-100">
            <h3 className="text-lg font-semibold text-gray-700 mb-4">AI Evaluation</h3>
            <div className="text-5xl font-bold text-center text-primary mb-4">
              {result.evaluation.score}/100
            </div>
            <p className="text-gray-600 mb-4">{result.evaluation.summary}</p>
            <h4 className="font-medium mt-4">Strengths</h4>
            <ul className="list-disc pl-5 text-sm text-gray-700 mb-4">
              {result.evaluation.strengths.map((s: string, i: number) => <li key={i}>{s}</li>)}
            </ul>
            <h4 className="font-medium mt-4">Improvements</h4>
            <ul className="list-disc pl-5 text-sm text-gray-700">
              {result.evaluation.improvements.map((s: string, i: number) => <li key={i}>{s}</li>)}
            </ul>
          </div>
        </div>
      )}
    </div>
  );
}
