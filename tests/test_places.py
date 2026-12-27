import unittest

from radar import geo, places


class PlacesTest(unittest.TestCase):
    def test_repeats_collapse(self):
        self.assertEqual(places.tidy("Berlin, Germany · Germany · 🇩🇪 Berlin"), "Berlin, Germany")
        self.assertEqual(places.tidy("Berlin, DE · DE · Berlin, DE · DE"), "Berlin, DE")
        self.assertEqual(places.tidy("Paris, France · Berlin, Germany"), "Paris, France · Berlin, Germany")

    def test_misread_places_drop(self):
        self.assertEqual(places.tidy("Noushi, Dilolo, Lualaba, COD"), "")
        self.assertEqual(places.tidy("Office, Machaze, Manica, MOZ; Bratislava, SVK"), "Bratislava, SVK")

    def test_tidy_twice_is_the_same(self):
        for loc in ("Berlin, Germany · Germany · 🇩🇪 Berlin", "🇯🇵 港区, 東京都 · 港区, 東京都", "🇺🇸 US · Multiple locations", "6 places"):
            self.assertEqual(places.tidy(places.tidy(loc)), places.tidy(loc))

    def test_flag_is_a_country(self):
        self.assertEqual(geo.countries_in("🇺🇸 US"), ["US"])
        self.assertEqual(geo.countries_in("🇯🇵 港区, 東京都"), ["JP"])
        self.assertEqual(geo.countries_in(places.tidy("🇯🇵 港区, 東京都")), ["JP"])

    def test_the_country_of_an_address_is_at_its_end(self):
        for text, want in (("Berlin, BE, DE", ["DE"]), ("München, BY, Germany", ["DE"]), ("Cork, CO, IE", ["IE"]), ("Ulm, DE, 89077", ["DE"]),
                           ("Budapest, PE, HU, 1062", ["HU"]), ("London, GB, EC4M 7NG", ["GB"]), ("San Jose, San José, CRI", ["CR"]),
                           ("Cambridge, MA, USA", ["US"]), ("New Mexico, USA", ["US"]), ("Toronto, ON, CAN", ["CA"]), ("DEU", ["DE"]),
                           ("Playa Vista, CA 90094", ["US"]), ("London, Paris, Vienna", ["AT", "FR", "GB"]), ("Vilnius, Warsaw, Poland", ["LT", "PL"]),
                           ("DE / AT / CH", ["DE", "AT", "CH"]), ("Noushi, Dilolo, Lualaba, COD", [])):
            self.assertEqual(sorted(geo.countries_in(text)), sorted(want), text)

    def test_place_leaves_the_company_name(self):
        self.assertEqual(places.split_company("Netrolynx AI — United States - Jobs"), ("Netrolynx AI", "United States"))
        self.assertEqual(places.split_company("BJAK — Greater Dublin"), ("BJAK", "Greater Dublin"))
        self.assertEqual(places.split_company("Rocket — Michigan, United States"), ("Rocket", "Michigan, United States"))
        self.assertEqual(places.split_company("Frays.ai - Coalition Intelligence"), ("Frays.ai - Coalition Intelligence", ""))
        self.assertEqual(places.split_company("Open Home Foundation"), ("Open Home Foundation", ""))

    def test_badge(self):
        self.assertEqual(places.badge("Office in Germany", "Munich, Germany", ["DE"]), "Office in Munich, Germany")
        self.assertEqual(places.badge("In Germany, not listed as remote", "Köln, Germany", ["DE"]), "In Köln, Germany, not listed as remote")
        self.assertEqual(places.badge("Based in Hungary", "Hungary · Budapest, Hungary", ["HU"]), "Based in Budapest, Hungary")
        # several towns, remote, codes and countries: the verdict stays as it is
        self.assertEqual(places.badge("Office in Germany", "Munich, Germany · Berlin, Germany", ["DE"]), "Office in Germany")
        self.assertEqual(places.badge("Remote in Germany; check if Hungary works", "Berlin, Germany", ["DE"]), "Remote in Germany; check if Hungary works")
        self.assertEqual(places.badge("Office in United Kingdom", "GBFLT02 - Feltham - Unit 27", ["GB"]), "Office in United Kingdom")
        self.assertEqual(places.badge("Office in United Kingdom", "GB.London.Nova North", ["GB"]), "Office in United Kingdom")
        self.assertEqual(places.badge("Office in United Kingdom", "HATFIELD, United Kingdom", ["GB"]), "Office in Hatfield, United Kingdom")
        self.assertEqual(places.badge("Office in Singapore", "Singapore, Singapore", ["SG"]), "Office in Singapore")


if __name__ == "__main__":
    unittest.main()
