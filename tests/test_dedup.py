import unittest

from radar import dedup
from radar.model import canonical_job_url, dedup_company, dedup_title, is_bad_company


class DedupHelpers(unittest.TestCase):
    def test_canonical_url(self):
        self.assertEqual(
            canonical_job_url("https://boards.greenhouse.io/acme/jobs/123?utm_source=x"),
            canonical_job_url("https://job-boards.greenhouse.io/acme/jobs/123/"),
        )
        self.assertEqual(
            canonical_job_url("https://jobs.ashbyhq.com/zable/a195d2de-1fc0-4baf-bf60-4c1c9a6683b5/application"),
            canonical_job_url("https://jobs.ashbyhq.com/zable/a195d2de-1fc0-4baf-bf60-4c1c9a6683b5"),
        )
        self.assertEqual(
            canonical_job_url("https://1komma5grad.jobs.personio.com/job/2619626?language=en"),
            canonical_job_url("https://1komma5grad.jobs.personio.com/job/2619626/apply"),
        )
        # Generic/auth URLs must never become dedup keys
        self.assertIsNone(canonical_job_url("https://account.ycombinator.com/authenticate"))
        self.assertIsNone(canonical_job_url("https://www.example.com/careers"))
        # Query-based job IDs stay distinct
        self.assertNotEqual(
            canonical_job_url("https://thrivemarketjobs.com/job_posting.html?id=111&gh_jid=111"),
            canonical_job_url("https://thrivemarketjobs.com/job_posting.html?id=222&gh_jid=222"),
        )

    def test_company_and_title_normalization(self):
        self.assertEqual(dedup_company("Monzo"), dedup_company("Monzo Bank"))
        self.assertEqual(dedup_company("Wikimedia"), dedup_company("Wikimedia Foundation"))
        self.assertEqual(dedup_company("Eucalyptus"), dedup_company("Careers at Eucalyptus"))
        self.assertEqual(dedup_company("DEPT®"), dedup_company("DEPT"))
        self.assertEqual(dedup_company("Provident Financial Romania"), dedup_company("Provident Romania"))
        self.assertEqual(dedup_company("SAS KALIOP FRANCE"), dedup_company("Kaliop"))
        self.assertTrue(is_bad_company("🌍 Multiple locations"))
        self.assertTrue(is_bad_company("Greenhouse"))
        self.assertTrue(is_bad_company("Hybrid"))
        self.assertTrue(is_bad_company("🇬🇧 Osterley"))

        self.assertEqual(dedup_title("(Senior) Product Designer"), dedup_title("Senior Product Designer"))
        self.assertEqual(dedup_title("Sr. UI/UX Designer"), dedup_title("Senior UX/UI Designer"))
        self.assertEqual(dedup_title("Remote UI/UX Designer"), dedup_title("UI/UX Designer"))
        self.assertEqual(dedup_title("🧨 Senior Product Designer, Remote Job, November 2026"), dedup_title("Senior Product Designer"))
        self.assertEqual(
            dedup_title("Senior Product Designer - SKELAR", "SKELAR"),
            dedup_title("Senior Product Designer"),
        )
        self.assertEqual(
            dedup_title("UX / Product Design Leaders - France"),
            dedup_title("UX / Product Design Leaders - Germany"),
        )
        # Distinct teams/products stay distinct!
        self.assertNotEqual(
            dedup_title("Principal Product Designer - Banking"),
            dedup_title("Principal Product Designer - Payments"),
        )
        self.assertNotEqual(
            dedup_title("Product Designer (MyPassion)"),
            dedup_title("Product Designer (R&D)"),
        )


class DedupRecords(unittest.TestCase):
    def test_same_url_merges_ats_and_junk_uxjobs(self):
        recs = {
            "a": {"id": "a", "title": "Senior Product Designer", "company": "Cosuno", "url": "https://jobs.ashbyhq.com/cosuno/4a13319f",
                  "kind": "ats", "live": "verified", "hu": "no", "huw": "Remote, Germany-wide only", "loc": "Berlin", "cc": ["DE"],
                  "score": 78, "sources": [{"n": "Stapply", "k": "ats"}], "tags": ["top-eu"], "first": "2026-12-04", "res": True},
            "b": {"id": "b", "title": "Senior Product Designer - Cosuno", "company": "Remote", "url": "https://jobs.ashbyhq.com/cosuno/4a13319f",
                  "kind": "board", "live": "page live", "hu": "maybe", "huw": "Remote, country not stated", "loc": "Remote", "cc": [],
                  "score": 59, "sources": [{"n": "UX Jobs", "k": "board"}], "tags": [], "first": "2026-12-05"},
        }
        out, merged, dropped = dedup.dedup_records(recs)
        self.assertEqual((len(out), merged, dropped), (1, 1, ["b"]))
        p = out["a"]
        self.assertEqual((p["company"], p["hu"]), ("Cosuno", "no"))
        self.assertEqual({s["n"] for s in p["sources"]}, {"Stapply", "UX Jobs"})

    def test_multi_region_siblings_keep_hungary_yes(self):
        recs = {
            "eu": {"id": "eu", "title": "Product Designer - Remote Europe", "company": "Pennylane SAS",
                   "url": "https://jobs.ashbyhq.com/pennylane/11111111-1111-1111-1111-111111111111",
                   "kind": "ats", "live": "verified", "hu": "yes", "huw": "Remote, Europe", "loc": "Remote Europe", "cc": [],
                   "score": 76, "sources": [{"n": "Stapply", "k": "ats"}]},
            "de": {"id": "de", "title": "Product Designer - Germany", "company": "Pennylane SAS",
                   "url": "https://jobs.ashbyhq.com/pennylane/22222222-2222-2222-2222-222222222222",
                   "kind": "ats", "live": "verified", "hu": "no", "huw": "Remote, Germany-wide only", "loc": "Germany", "cc": ["DE"],
                   "score": 74, "sources": [{"n": "Stapply", "k": "ats"}]},
        }
        out, merged, _ = dedup.dedup_records(recs)
        self.assertEqual((len(out), merged), (1, 1))
        self.assertEqual(next(iter(out.values()))["hu"], "yes")

    def test_shared_aggregator_domains_do_not_false_merge(self):
        recs = {
            f"id{i}": {"id": f"id{i}", "title": "Senior Product Designer", "company": f"Company{i}",
                       "url": f"https://some-new-board.example/job/{i}", "dom": "some-new-board.example",
                       "kind": "board", "live": "page live", "hu": "maybe", "score": 60, "sources": [{"n": "Board", "k": "board"}]}
            for i in range(4)
        }
        out, merged, _ = dedup.dedup_records(recs)
        self.assertEqual((len(out), merged), (4, 0))

    def test_jobgether_different_partner_roles_stay_separate(self):
        recs = {
            "a": {"id": "a", "title": "Senior Product Designer - Remote (New York)", "company": "Jobgether",
                  "url": "https://jobs.lever.co/jobgether/11111111-1111-1111-1111-111111111111",
                  "kind": "ats", "live": "verified", "hu": "no", "score": 70, "sources": [{"n": "Stapply", "k": "ats"}]},
            "b": {"id": "b", "title": "Senior Product Designer", "company": "Jobgether",
                  "url": "https://jobs.lever.co/jobgether/22222222-2222-2222-2222-222222222222",
                  "kind": "ats", "live": "verified", "hu": "yes", "score": 75, "sources": [{"n": "Stapply", "k": "ats"}]},
        }
        out, merged, _ = dedup.dedup_records(recs)
        self.assertEqual((len(out), merged), (2, 0))


    def test_cross_board_same_description_merges_abbreviated_company(self):
        snip = ("Social Discovery Group is a global group of social discovery companies. SDG solves the problems "
                "of loneliness, isolation, and disconnection with digital reality and AI products across Europe.")
        recs = {
            "a": {"id": "a", "title": "Senior Product Designer", "company": "Social Discovery Group",
                  "url": "https://breezy.hr/sdg/1", "kind": "ats", "live": "verified", "hu": "maybe", "score": 72,
                  "snip": snip, "sources": [{"n": "Stapply", "k": "ats"}]},
            "b": {"id": "b", "title": "Remote Senior Product Designer", "company": "Sdg",
                  "url": "https://himalayas.app/companies/sdg/jobs/senior-product-designer", "kind": "board",
                  "live": "page live", "hu": "maybe", "score": 68, "snip": snip, "sources": [{"n": "Himalayas", "k": "board"}]},
            # Different role at the same company with same intro must NOT merge!
            "c": {"id": "c", "title": "Head of Design (AI Startup)", "company": "Social Discovery Group",
                  "url": "https://breezy.hr/sdg/2", "kind": "ats", "live": "verified", "hu": "yes", "score": 76,
                  "snip": snip, "sources": [{"n": "Stapply", "k": "ats"}]},
        }
        out, merged, _ = dedup.dedup_records(recs)
        self.assertEqual((len(out), merged), (2, 1))
        self.assertEqual({s["n"] for s in out["a"]["sources"]}, {"Stapply", "Himalayas"})


if __name__ == "__main__":
    unittest.main()
