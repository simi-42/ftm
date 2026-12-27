import unittest

from radar import run
from radar.run import _same_title, _title_key


class Titles(unittest.TestCase):
    def test_title_key_keeps_level_drops_place(self):
        self.assertEqual(_title_key("Senior Product Designer - Remote (EMEA)"), "senior product designer")
        self.assertEqual(_title_key("UX Designer, Payments"), "ux designer")
        self.assertEqual(_title_key("[Remote] Product Designer | Berlin"), "product designer")

    def test_same_title(self):
        self.assertTrue(_same_title("senior product designer", "senior product designer growth"))
        self.assertTrue(_same_title("product experience designer ux", "product experience designer"))
        self.assertFalse(_same_title("senior product designer", "ux researcher"))
        self.assertFalse(_same_title("", "product designer"))


class TidyRun(unittest.TestCase):
    def tidy(self, *recs):
        r = run.Run.__new__(run.Run)
        r.cur = {j["id"]: j for j in recs}
        r.state, r.ok_boards, r.stapply_fresh = {"jobs": {}}, set(), False
        r.stapply_covers = lambda k: False
        r.tidy()
        return r.cur

    def test_search_find_joins_the_company_board_ad(self):
        base = {"title": "Lead Product Designer", "hu": "no", "wp": "remote", "snip": "", "tags": [], "emp": []}
        cur = self.tidy(
            dict(base, id="a", company="Rocket", kind="ats", live="verified", loc="Michigan, United States", cc=["US"], huw="Remote, United States only",
                 url="https://quickenloans.wd5.myworkdayjobs.com/x/job/1", first="2026-12-24", sources=[{"n": "Company board", "k": "ats"}]),
            dict(base, id="b", company="Rocket — Michigan, United States", kind="search", live="unverified", hu="maybe", wp="unknown",
                 url="https://www.linkedin.com/jobs/view/1", first="2026-12-18", sources=[{"n": "LinkedIn (search)", "k": "search"}]))
        self.assertEqual(list(cur), ["a"])
        self.assertEqual((cur["a"]["posts"], cur["a"]["first"], [s["n"] for s in cur["a"]["sources"]]), (2, "2026-12-18", ["Company board", "LinkedIn (search)"]))

    def test_misread_countries_are_corrected_for_office_jobs(self):
        base = {"title": "UX Designer", "company": "X", "kind": "ats", "live": "verified", "hu": "no", "huw": "", "snip": ""}
        cur = self.tidy(dict(base, id="a", wp="hybrid", loc="Berlin, BE, DE", cc=["DE", "BE"], url="https://x.test/1"),
                        dict(base, id="b", title="UX Lead", wp="unknown", loc="🇩🇪 Global", cc=["ES"], url="https://x.test/2"),
                        dict(base, id="c", title="UI Designer", wp="remote", loc="Berlin, DE", cc=["DE", "FR"], url="https://x.test/3"))
        self.assertEqual((cur["a"]["cc"], cur["a"]["place"]), (["DE"], "Hybrid in Berlin, Germany"))
        self.assertEqual((cur["b"]["cc"], cur["c"]["cc"]), (["ES"], ["DE", "FR"]))

    def test_place_in_the_company_name_reaches_the_verdict(self):
        j = self.tidy({"id": "c", "title": "UI/UX Designer", "company": "Netrolynx AI — United States - Jobs", "kind": "search", "live": "unverified", "hu": "maybe",
                       "huw": "Location and remote policy not stated", "wp": "unknown", "url": "https://www.linkedin.com/jobs/view/2", "snip": ""})["c"]
        self.assertEqual((j["company"], j["hu"], j["place"]), ("Netrolynx AI", "no", "In United States, not listed as remote"))


if __name__ == "__main__":
    unittest.main()
