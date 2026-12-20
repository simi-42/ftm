import unittest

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


if __name__ == "__main__":
    unittest.main()
