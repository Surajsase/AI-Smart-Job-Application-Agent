import unittest

from nlp.matcher import score_match, rank_jobs, learning_path_from_gaps


class MatcherTests(unittest.TestCase):
    def test_score_match_returns_explanation(self):
        out = score_match(
            user_skills=["Python", "SQL", "Docker"],
            job_skills=["python", "sql", "kubernetes"],
            job_description="Need python and sql for backend services",
            user_experience=4,
            posted_at="2026-04-12T10:00:00+00:00",
        )
        self.assertIn("score", out)
        self.assertIn("explanation", out)
        self.assertGreaterEqual(out["score"], 0.0)

    def test_rank_jobs_top_n(self):
        jobs = [
            {"title": "A", "required_skills": ["python"], "description": "python", "posted_at": ""},
            {"title": "B", "required_skills": ["java"], "description": "java", "posted_at": ""},
        ]
        ranked = rank_jobs(["python"], jobs, top_n=1)
        self.assertEqual(len(ranked), 1)
        self.assertEqual(ranked[0]["title"], "A")

    def test_learning_path(self):
        path = learning_path_from_gaps({"kubernetes": 3, "sql": 2})
        self.assertEqual(path[0]["step"], 1)
        self.assertIn("eta", path[0])


if __name__ == "__main__":
    unittest.main()
