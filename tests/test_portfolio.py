import unittest

from radar.portfolio import country_of, portfolio_domains, raised_by, round_of, stage_of


class PortfolioTest(unittest.TestCase):
    def test_round(self):
        self.assertEqual(round_of("Podero raises €12M Series A to cut home energy bills"), ("Series A", "Growth"))
        self.assertEqual(round_of("Traceless closes pre-seed round"), ("Pre-seed", "Early"))
        self.assertEqual(round_of("Monta lands €150M in Series C"), ("Series C", "Scale"))
        self.assertEqual(round_of("Company opens new office"), (None, None))

    def test_raised_by(self):
        self.assertTrue(raised_by("Rabot Energy", "Rabot Energy secures $50M to transform homes into a virtual power plant"))
        self.assertTrue(raised_by("Reverse", "H&M invests in Reverse, joining its first round"))
        self.assertTrue(raised_by("Fairly Made", "Sustainable Fashion Startup Fairly Made Raises $16 Million"))
        self.assertFalse(raised_by("Loop", "Discovery Loop Raises $1.2B for Automated AI Research"))
        self.assertFalse(raised_by("Arm", "Arm-backed Nuvacore raises $200m at $2.2bn valuation"))
        self.assertFalse(raised_by("Ember", "Ember LifeSciences announces new strategic investments"))
        self.assertFalse(raised_by("Polkadot", "Polkadot (DOT) Price Prediction: Weak spot tape, negative funding"))
        self.assertFalse(raised_by("Sonnen", "Israel Adesanya compared to Ronda Rousey as Chael Sonnen raises UFC contract concerns"))

    def test_stage_from_amount(self):
        self.assertEqual(stage_of(None, "€6.1 million"), ("Growth", True))
        self.assertEqual(stage_of(None, "$1.5M"), ("Early", True))
        self.assertEqual(stage_of("Series C", None), ("Scale", False))

    def test_country(self):
        self.assertEqual(country_of("podero.at", ""), "AT")
        self.assertEqual(country_of("axle.energy", "Axle Energy Ltd, London, United Kingdom"), "GB")
        self.assertEqual(country_of("okta.com", "San Francisco, CA 94105. Offices in London"), "other")
        self.assertIsNone(country_of("x.com", "We make great aroma products"))   # 'roma' inside a word is not Rome

    def test_domains(self):
        page = ('<a href="https://www.podero.at">Podero</a><a href="https://linkedin.com/company/x"></a>'
                '<a href="https://planet-a.com/team">Team</a><img src="https://cdn.example.com/logo.png">'
                '<script>{"url":"https:\\/\\/wildplastic.com\\/"}</script>')
        self.assertEqual(portfolio_domains("https://planet-a.com/portfolio", page), ["podero.at", "wildplastic.com"])


if __name__ == "__main__":
    unittest.main()
