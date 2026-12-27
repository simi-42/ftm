import json
import pathlib
import unittest

from radar import classify
from radar.model import make_job

classify.set_profile(json.loads((pathlib.Path(__file__).parent.parent / "config" / "filters.json").read_text()))


def elig(locations=None, desc="", remote=None, workplace=None, title="Senior Product Designer", questions=None):
    j = make_job(title=title, company="X", url="u", source="s", kind="ats", locations=locations or [], remote=remote, workplace=workplace, description=desc)
    if questions:
        j["screening_questions"] = questions
    low = (title + "\n" + desc).lower()
    wp = classify.workplace(j, low)
    return wp, classify.geo_and_eligibility(j, low, wp)


class Titles(unittest.TestCase):
    def test_family(self):
        f = classify.title_family
        self.assertEqual(f("Senior Product Designer"), "core")
        self.assertEqual(f("UX/UI Designer (m/w/d)"), "core")
        self.assertEqual(f("Product Designer, Design Systems"), "core")
        self.assertEqual(f("Lead Product Designer"), "leadership")
        self.assertEqual(f("Head of Design"), "leadership")
        self.assertEqual(f("Design Systems Engineer"), "adjacent")
        self.assertEqual(f("Design Engineer"), "adjacent")
        self.assertIsNone(f("UX Researcher"))
        self.assertIsNone(f("Graphic Designer"))
        self.assertIsNone(f("Product Manager, Design Tools"))
        self.assertIsNone(f("Senior Backend Engineer"))
        self.assertIsNone(f("Industrial Product Designer"))
        self.assertIsNone(f("Marketing Designer"))
        self.assertEqual(f("Senior Designer"), "adjacent")

    def test_seniority(self):
        s = classify.seniority
        self.assertEqual(s("Senior Product Designer"), "senior")
        self.assertEqual(s("Staff Product Designer"), "staff")
        self.assertEqual(s("Product Designer"), "unspecified")
        self.assertEqual(s("Junior UX Designer"), "junior")
        self.assertEqual(s("UX Design Intern"), "intern")
        self.assertEqual(s("Mid/Senior Product Designer"), "senior")
        self.assertEqual(s("Product Designer, Early Stage"), "unspecified")
        self.assertEqual(s("Product Designer II"), "mid")


class Eligibility(unittest.TestCase):
    def test_hungary(self):
        wp, g = elig(["Budapest, Hungary"], workplace="Hybrid")
        self.assertEqual((wp, g["hu"], g["region"]), ("hybrid", "yes", "Hungary"))

    def test_remote_europe(self):
        wp, g = elig(["Remote - Europe"])
        self.assertEqual((wp, g["hu"]), ("remote", "yes"))
        wp, g = elig(["Berlin, Germany"], remote=True, desc="You can work remotely from anywhere in Europe.")
        self.assertEqual(g["hu"], "yes")

    def test_remote_worldwide(self):
        wp, g = elig(["Anywhere"], remote=True)
        self.assertEqual(g["hu"], "yes")

    def test_remote_us_only(self):
        wp, g = elig(["Remote, US"], remote=True)
        self.assertEqual(g["hu"], "no")
        wp, g = elig(["New York, NY"], remote=True, desc="Candidates must be authorized to work in the United States.")
        self.assertEqual(g["hu"], "no")

    def test_timezone(self):
        wp, g = elig(["Remote"], remote=True, desc="We hire anyone between UTC-1 and UTC+3.")
        self.assertEqual((g["hu"], g["hu_why"]), ("yes", "Remote, your time zone allowed"))
        wp, g = elig(["Remote"], remote=True, desc="Must work in UTC-8 to UTC-5 hours.")
        self.assertEqual(g["hu"], "no")

    def test_remote_one_country(self):
        wp, g = elig(["Remote, Germany"], remote=True)
        self.assertEqual(g["hu"], "maybe")
        wp, g = elig(["Remote, Germany"], remote=True, desc="You must be based in Germany.")
        self.assertEqual(g["hu"], "no")

    def test_eu_work_rights(self):
        wp, g = elig(["Remote"], remote=True, desc="You need the right to work in the EU.")
        self.assertEqual(g["hu"], "yes")

    def test_perk_not_policy(self):
        wp, g = elig(["Remote, Netherlands"], remote=True, desc="Perks: work from anywhere for up to 4 weeks a year.")
        self.assertEqual(g["hu"], "maybe")

    def test_onsite_elsewhere(self):
        wp, g = elig(["London, UK"], workplace="On-site")
        self.assertEqual((wp, g["hu"]), ("onsite", "no"))

    def test_americas(self):
        wp, g = elig(["North America"], remote=True, desc="Work from anywhere in North America.")
        self.assertEqual(g["hu"], "no")
        wp, g = elig(["US Only", "Anywhere in the World"], remote=True)
        self.assertEqual(g["hu"], "no")
        wp, g = elig(["United States"], remote=True, desc="Time zones: CET +/- 2 hours allowed.")
        self.assertEqual(g["hu"], "maybe")
        wp, g = elig(["Remote"], remote=True, desc="You can work from anywhere in the world.")
        self.assertEqual(g["hu"], "yes")

    def test_unknown(self):
        wp, g = elig([])
        self.assertEqual(g["hu"], "maybe")

    def test_country_wide_and_apply_questions(self):
        # 1KOMMA5° real-world case: Germany-wide + apply form question
        wp, g = elig(["Remote"], remote=True,
                     desc="You work remotely (Germany-wide), with offices in Hamburg, Berlin or Munich.")
        self.assertEqual((wp, g["hu"], g["countries"]), ("remote", "no", ["DE"]))
        self.assertIn("Germany", g["hu_why"])

        wp, g = elig(["Remote"], remote=True,
                     desc="Great product design role.",
                     questions=["Are you already living in Germany or are you in the process of moving to Germany within the next 3 months?"])
        self.assertEqual((g["hu"], g["countries"]), ("no", ["DE"]))
        self.assertIn("apply form", g["hu_why"].lower())

        # Plain single-country remote without explicit lock stays 'maybe' (Balanced mode)
        wp, g = elig(["Berlin"], remote=True, desc="Design our B2B SaaS platform.")
        self.assertEqual(g["hu"], "maybe")

    def test_false_positive_regressions(self):
        # Wk Ireland case: "remote from anywhere in Ireland" is NOT worldwide
        wp, g = elig(["IRL - Dublin"], remote=True,
                     desc="Whether that be in the office, remote from anywhere in Ireland, or a mix.")
        self.assertEqual(g["hu"], "no")

        # OLX Spain case: CET timezone must NOT override explicit Spain country restriction to 'yes'
        wp, g = elig(["Spain"], remote=True, desc="Time zones: CET +/- 2 hours allowed.")
        self.assertEqual(g["hu"], "maybe")

        # Cavallo US case: US timezone overlap must NOT upgrade US-only to 'maybe'
        wp, g = elig(["United States"], remote=True, desc="Requires EST working hours overlap.")
        self.assertEqual(g["hu"], "no")

        # Lingraphica US case: fully remote within the U.S.
        wp, g = elig(["Princeton, NJ, us"], remote=True,
                     desc="This is a fully remote role within the U.S.; Must be able to travel within the U.S.")
        self.assertEqual((g["hu"], g["countries"]), ("no", ["US"]))

        # Subregions that exclude Hungary: DACH, Nordics, Baltics, Benelux
        for sub in ("Remote - DACH", "Remote (Nordics)", "Remote, Benelux", "Baltics"):
            wp, g = elig([sub], remote=True)
            self.assertEqual(g["hu"], "no", sub)

        # Product marketing copy "from anywhere" must NOT trigger worldwide remote
        wp, g = elig(["Remote"], remote=True, desc="Our customers manage their fleets from anywhere in real time.")
        self.assertEqual(g["hu"], "maybe")

        # Company HQ ("Germany-based startup") must NOT block Europe-wide remote
        wp, g = elig(["Remote - Europe"], remote=True, desc="We are a Germany-based startup hiring remotely across Europe.")
        self.assertEqual(g["hu"], "yes")

    def test_geo_edge_cases(self):
        from radar import geo
        self.assertEqual(geo.countries_in("Playa Vista, CA or Remote"), ["US"])
        self.assertEqual(geo.countries_in("München, Bayern, DE"), ["DE"])
        self.assertEqual(geo.countries_in("Berlin, DE"), ["DE"])
        self.assertEqual(geo.countries_in("MK | RO | HR | SK | BG"), ["MK", "RO", "HR", "SK", "BG"])
        self.assertEqual(geo.countries_in("Lahore, Islamabad"), ["PK"])
        self.assertEqual(geo.countries_in("Accra, Greater Accra Region"), ["GH"])
        self.assertFalse(geo.has_any("fleet street eugene", geo.EUROPE_WORDS))


class Impact(unittest.TestCase):
    def test_signals(self):
        f = classify.impact_text
        self.assertTrue(f("we are a certified b corp building tools for farmers"))
        self.assertTrue(f("our nonprofit helps refugees"))
        self.assertTrue(f("we help brands cut carbon emissions across their supply chain"))
        self.assertIsNone(f("work in a fast-paced environment with equity and a charity day"))
        self.assertIsNone(f("we use django and mongodb"))


class Employment(unittest.TestCase):
    def test_types(self):
        j = make_job(title="Freelance Product Designer", company="X", url="u", source="s", kind="ats", emp=["Contract"])
        self.assertEqual(set(classify.employment(j, "")), {"contract", "freelance"})
        j = make_job(title="Product Designer", company="X", url="u", source="s", kind="ats", emp=["FullTime"])
        self.assertEqual(classify.employment(j, ""), ["full-time"])


class Languages(unittest.TestCase):
    def test_flags(self):
        f = classify.language_flags("we need someone with fluent french and english")
        self.assertTrue(any("French" in x for x in f))
        f = classify.language_flags("english is our working language. german is a plus.")
        self.assertEqual(f, [])
        self.assertEqual(classify.language_flags("you bring fluent german and english"), ["needs German"])


class MergedEligibility(unittest.TestCase):
    """A job seen on several sources gets one Hungary decision from all of them."""
    def setUp(self):
        from radar.run import Run
        self.run = Run.__new__(Run)
        self.base = dict(title="Senior Product Designer", kind="board", tags=[], description="", geo_hint=[])

    def test_hybrid_abroad_beats_a_source_without_location(self):
        a = dict(self.base, locations=[], wp="unknown")
        b = dict(self.base, locations=["London, UK"], wp="hybrid")
        self.assertEqual(self.run._merged_eligibility([a, b], a, "Hybrid, London office")["hu"], "no")

    def test_hungarian_company_without_city(self):
        j = dict(self.base, locations=[], wp="hybrid", tags=["hungary"], kind="ats")
        self.assertEqual(self.run._merged_eligibility([j], j, "Hybrid role")["hu"], "yes")


class YearsOfExperience(unittest.TestCase):
    def test_level_from_the_ad(self):
        from radar import classify
        self.assertEqual(classify.years_required("Bring 2 to 4 years of experience in product design"), (2, "2 to 4 years"))
        self.assertEqual(classify.level_from_years(2), "mid")
        self.assertEqual(classify.years_required("You have 5+ years of experience designing SaaS")[0], 5)
        self.assertEqual(classify.level_from_years(5), "senior")
        self.assertIsNone(classify.years_required("We have been around for 10 years and now serve 2M users"))


if __name__ == "__main__":
    unittest.main()
