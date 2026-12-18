"use client";

import { useEffect, useState } from "react";
import { fetchWithAuth } from "@/lib/api";

interface UserProfile {
  name: string;
  target_role: string;
  experience: number;
}

export default function DashboardPage() {
  const [profile, setProfile] = useState<UserProfile | null>(null);

  useEffect(() => {
    fetchWithAuth("/users/me")
      .then(res => res.json())
      .then(data => setProfile(data))
      .catch(console.error);
  }, []);

  return (
    <div className="p-8">
      <h1 className="text-3xl font-bold mb-6">Dashboard Overview</h1>
      
      {profile && (
        <div className="bg-white p-6 rounded-xl shadow-sm border border-gray-100 mb-8">
          <h2 className="text-xl font-semibold mb-2">Welcome back, {profile.name}!</h2>
          <p className="text-gray-600">Target Role: <span className="font-medium text-primary">{profile.target_role || "Not set"}</span></p>
          <p className="text-gray-600">Experience: <span className="font-medium">{profile.experience || 0} years</span></p>
        </div>
      )}

      <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
        <div className="bg-white p-6 rounded-xl shadow-sm border border-gray-100">
          <h3 className="text-lg font-semibold text-gray-700 mb-2">Applications Sent</h3>
          <p className="text-4xl font-bold text-primary">0</p>
        </div>
        <div className="bg-white p-6 rounded-xl shadow-sm border border-gray-100">
          <h3 className="text-lg font-semibold text-gray-700 mb-2">Jobs Matched</h3>
          <p className="text-4xl font-bold text-indigo-600">0</p>
        </div>
        <div className="bg-white p-6 rounded-xl shadow-sm border border-gray-100">
          <h3 className="text-lg font-semibold text-gray-700 mb-2">Profile Score</h3>
          <p className="text-4xl font-bold text-green-600">N/A</p>
        </div>
      </div>
    </div>
  );
}
