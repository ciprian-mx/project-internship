import unittest

from app import score
from tests.helpers import PROFILE

ME = dict(PROFILE, skills=["Python", "C++", "SQL", "Git", "Docker", "scikit-learn"], work={"EU": {"ok": True}, "US": {"ok": False}},
          search={"season": 2027, "regions": {"EU": 3, "US": 1}, "roles": {"ml": 3, "software": 2, "research": 2, "data": 1}})

TEXT = """We are Acme, and we run on Snowflake and Kubernetes.

Requirements
- You are pursuing a bachelor's degree in Computer Science, Statistics or a related field
- Good Python
- Experience with PyTorch or TensorFlow
- C++, Java, or similar

Nice to have
- Spark and Kafka
"""


class Skills(unittest.TestCase):
    def names(self, text, company=""):
        return [n for n, _ in score.needs(text, company)]

    def test_requirements_and_alternatives(self):
        needs = {tuple(n): w for n, w in score.needs(TEXT, "Acme")}
        self.assertEqual(needs[("Python",)], 2)
        self.assertEqual(needs[("PyTorch", "TensorFlow")], 2)  # one of them is enough
        self.assertEqual(needs[("C++", "Java")], 2)
        self.assertEqual((needs[("Spark",)], needs[("Kafka",)]), (1, 1))
        self.assertLess(needs[("Kubernetes",)], 1)  # what the company says about itself counts little
        self.assertNotIn(("Statistics",), needs)  # the subject of a degree is not a skill

    def test_words_that_only_look_like_skills(self):
        self.assertEqual(self.names("Requirements:\n- You react to change swiftly and go the extra mile\n- R&D spirit\n- An agile mind\n- Networking events every month"), [])
        self.assertEqual(self.names("We work in Go, Rust and Java."), [["Go", "Rust", "Java"]])
        self.assertEqual(self.names("- Python, Java or Go\n- Ready to go"), [["Python", "Java", "Go"]])
        self.assertEqual(self.names("Snowflake loads data.", "Snowflake"), [])

    def test_your_list(self):
        have = score.mine({"skills": ["Next.js", "Linux/Bash", "C++"]})
        self.assertTrue({"Next.js", "React", "JavaScript", "Linux", "Bash", "C++"} <= have)
        self.assertNotIn("C", have)


class Score(unittest.TestCase):
    def rate(self, title, region, text=TEXT, **kw):
        return score.of(dict({"title": title, "region": region, "company": "Acme", "state": "new", "fit": score.read(text, ME, region, title, "Acme") if text else {}}, **kw), ME)

    def test_parts_add_up(self):
        r = self.rate("Machine Learning Intern", "EU")
        self.assertEqual(r["total"], sum(p[1] for p in r["parts"]))
        self.assertEqual([p[0] for p in r["parts"]], ["Role", "Skills", "Can you apply", "Place"])
        self.assertEqual([p[1] for p in r["parts"] if p[0] != "Skills"], [30, 25, 15])
        self.assertIn("Python", r["has"])
        self.assertIn("PyTorch or TensorFlow", r["lacks"])
        self.assertTrue(r["sure"])

    def test_the_sentence_counts_things_not_names(self):
        said = lambda text: self.rate("Software Engineer Intern", "EU", text)["parts"][1][3]
        self.assertEqual(said("Requirements:\n- Python, Java or Go\n- Kafka"), "You meet 1 of the 2 things it asks for")
        self.assertEqual(said("Requirements:\n- Rust\n- Kafka"), "You meet none of the 2 things it asks for")
        self.assertEqual(said("Requirements:\n- Python"), "It asks for one thing, and you have it")
        self.assertEqual(said("Requirements:\n- Kafka"), "It asks for one thing, and it is not on your list")

    def test_order(self):
        ml, software, abroad = self.rate("Machine Learning Intern", "EU"), self.rate("Software Engineer Intern", "EU"), self.rate("Software Engineer Intern", "US")
        self.assertGreater(ml["total"], software["total"])
        self.assertGreater(software["total"], abroad["total"])

    def test_a_missing_place_counts_half(self):
        self.assertEqual(self.rate("Software Engineer Intern", "", location="")["parts"][3][1], 7)
        self.assertEqual(self.rate("Software Engineer Intern", "Other", location="Tokyo")["parts"][3][1], 0)

    def test_closed_never_looks_good(self):
        r = self.rate("Machine Learning Intern", "EU", "You are enrolled in a PhD programme. You write Python.")
        self.assertLessEqual(r["total"], 30)

    def test_unread_is_an_estimate(self):
        r = self.rate("Machine Learning Intern", "EU", "")
        self.assertFalse(r["sure"])
        self.assertGreater(r["total"], 50)

    def test_better_list_better_score(self):
        x = {"title": "ML Intern", "region": "EU", "fit": score.read(TEXT, ME, "EU", "ML Intern", "Acme")}
        more = dict(ME, skills=ME["skills"] + ["PyTorch", "Spark", "Kafka"])
        self.assertGreater(score.of(x, more)["total"], score.of(x, ME)["total"])
        self.assertIn("Add your skills", score.of(x, dict(ME, skills=[]))["parts"][1][3])


if __name__ == "__main__":
    unittest.main()
