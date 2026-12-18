"use client";

import { useEffect, useState } from "react";
import { fetchWithAuth } from "@/lib/api";
import Link from "next/link";
import { useAuth } from "@/context/AuthContext";

export default function DashboardLayout({ children }: { children: React.ReactNode }) {
  const { logout } = useAuth();
  
  return (
    <div className="flex h-screen bg-gray-100">
      {/* Sidebar */}
      <aside className="w-64 bg-white border-r border-gray-200 flex flex-col">
        <div className="p-6 border-b border-gray-200">
          <h2 className="text-2xl font-bold text-primary">AI Job Agent</h2>
        </div>
        <nav className="flex-1 p-4 space-y-2">
          <Link href="/dashboard" className="block px-4 py-2 rounded-lg hover:bg-gray-100 text-gray-700">Overview</Link>
          <Link href="/resume" className="block px-4 py-2 rounded-lg hover:bg-gray-100 text-gray-700">Resume & Skills</Link>
          <Link href="/jobs" className="block px-4 py-2 rounded-lg hover:bg-gray-100 text-gray-700">Job Matcher</Link>
          <Link href="/applications" className="block px-4 py-2 rounded-lg hover:bg-gray-100 text-gray-700">Auto-Apply</Link>
          <Link href="/recruiters" className="block px-4 py-2 rounded-lg hover:bg-gray-100 text-gray-700">Recruiter Pitch</Link>
        </nav>
        <div className="p-4 border-t border-gray-200">
          <button onClick={logout} className="w-full text-left px-4 py-2 text-red-600 hover:bg-red-50 rounded-lg">
            Logout
          </button>
        </div>
      </aside>

      {/* Main Content */}
      <main className="flex-1 overflow-y-auto">
        {children}
      </main>
    </div>
  );
}
