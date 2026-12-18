import Link from "next/link";

export default function LandingPage() {
  return (
    <main className="flex min-h-screen flex-col items-center justify-center p-24 bg-gradient-to-br from-blue-50 to-indigo-50 dark:from-gray-900 dark:to-gray-800">
      <div className="z-10 max-w-5xl w-full items-center justify-center font-mono text-sm flex flex-col gap-8">
        <h1 className="text-6xl font-bold tracking-tighter bg-clip-text text-transparent bg-gradient-to-r from-blue-600 to-indigo-600">
          AI Smart Job Agent
        </h1>
        <p className="text-xl text-gray-600 dark:text-gray-300 text-center max-w-2xl">
          Automate your job search, optimize your resume, and land interviews on autopilot.
        </p>
        
        <div className="flex gap-4 mt-8">
          <Link href="/login" className="px-8 py-3 rounded-full bg-primary text-primary-foreground font-semibold hover:bg-blue-600 transition shadow-lg hover:shadow-xl hover:-translate-y-1">
            Login
          </Link>
          <Link href="/register" className="px-8 py-3 rounded-full bg-white text-primary border border-primary font-semibold hover:bg-blue-50 transition shadow-lg hover:shadow-xl hover:-translate-y-1">
            Register
          </Link>
        </div>
      </div>
    </main>
  );
}
