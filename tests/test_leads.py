import json
import pathlib
import unittest

from radar import leads
from radar.model import TODAY

CFG = pathlib.Path(__file__).parent.parent / "config"


def rules():
    return leads.Rules(json.loads((CFG / "filters.json").read_text()), json.loads((CFG / "leads.json").read_text()),
                       [{"name": "Retraced"}, {"name": "Munch"}], ["Speedinvest", "Fashion for Good (+ Good Fashion Fund)"])


class Funding(unittest.TestCase):
    def test_funding_words(self):
        r = rules()
        self.assertTrue(r.is_funding("Circular fashion startup Foo raises €3M seed round"))
        self.assertTrue(r.is_funding("Speedinvest leads Bar's pre-seed round"))
        self.assertTrue(r.is_funding("1 millió eurós befektetést kapott a magyar startup"))
        self.assertFalse(r.is_funding("Ten tips for a greener office"))

    def test_categories_use_word_starts(self):
        r = rules()
        self.assertIn("Mobility", r.categories("new rail booking app"))
        self.assertNotIn("Mobility", r.categories("retail analytics"))
        self.assertIn("Supply-chain transparency", r.categories("traceability for brands"))

    def test_block_and_hungary_exception(self):
        r = rules()
        self.assertEqual(r.blocked("EV charging network raises €10M", hungary=False), "ev charging")
        self.assertIsNone(r.blocked("Budapest EV charging app raises €1M", hungary=True))
        self.assertEqual(r.blocked("Inditex invests in recycler", hungary=False), "inditex")

    def test_company_and_names(self):
        self.assertEqual(leads._company("Berlin-based circular startup Foo Bar raises €3M"), "Foo Bar")
        self.assertEqual(leads._company("Coventry-based BYOHM raises €5.98 million"), "BYOHM")
        self.assertEqual(leads._company("Europe's biggest rounds of 2026"), "")
        r = rules()
        self.assertEqual(r.match(r.known, "Retraced raises Series A"), ["Retraced"])
        self.assertEqual(r.match(r.funders, "led by Fashion for Good"), ["Fashion for Good (+ Good Fashion Fund)"])


class Gigs(unittest.TestCase):
    def test_place(self):
        self.assertEqual(leads._place("Remote, worldwide consultancy"), "yes")
        self.assertEqual(leads._place("Hybrid, UK"), "no")
        self.assertEqual(leads._place("Remote, India"), "maybe")
        self.assertEqual(leads._place("Budapest office"), "yes")

    def test_emp(self):
        self.assertEqual(leads._emp("Freelance / Contract, Remote"), "freelance")
        self.assertEqual(leads._emp("full-time, Hybrid"), "full-time")
        self.assertEqual(leads._emp("Consultant, 6 months"), "contract")

    def test_group_date(self):
        self.assertEqual(leads._gg_date("5/8/25"), "2025-05-08")
        self.assertEqual(leads._gg_date("10:42 AM"), TODAY)


class Carry(unittest.TestCase):
    def test_old_and_expired_leads_drop(self):
        from radar import http
        http.FIXTURES = {}   # every source fails offline: only carried-over leads remain
        try:
            prev = [{"id": "a", "type": "gig", "title": "Keep me", "first": TODAY, "date": TODAY},
                    {"id": "b", "type": "gig", "title": "Expired", "first": TODAY, "deadline": "2000-01-01"},
                    {"id": "c", "type": "funding", "title": "Too old", "first": "2000-01-01"}]
            out, stats = leads.collect(json.loads((CFG / "filters.json").read_text()), json.loads((CFG / "leads.json").read_text()), [], prev, log=lambda *a: None)
            self.assertEqual([x["id"] for x in out], ["a"])
            self.assertFalse(any(v["ok"] for v in stats["sources"].values()))
        finally:
            http.FIXTURES = None


if __name__ == "__main__":
    unittest.main()
