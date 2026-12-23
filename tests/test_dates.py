import unittest

from radar.dates import page_date


class PageDateTest(unittest.TestCase):
    def test_meta_first(self):
        page = ('<meta property="article:published_time" content="2025-03-19T08:00:00Z">'
                '<time datetime="2026-12-20">sidebar</time>')
        self.assertEqual(page_date(page), "2025-03-19")

    def test_time_after_headline(self):
        page = ('<nav><time datetime="2026-12-22T06:40">other story</time></nav>'
                '<h1>1 millió eurós befektetést kapott a denxpert</h1><time datetime="2024-06-25T00:00">x</time>'
                '<aside><time datetime="2026-12-18">other</time></aside>')
        self.assertEqual(page_date(page), "2024-06-25")

    def test_url_month_overrides_wrong_page_date(self):
        self.assertEqual(page_date('<time datetime="2026-12-20">x</time>', "https://site.com/2024/06/story/"), "2024-06-15")

    def test_url_month_only(self):
        self.assertEqual(page_date("", "https://www.eu-startups.com/2026/12/byohm-raises/"), "2026-12")

    def test_url_month_agrees(self):
        page = '<meta property="article:published_time" content="2026-12-15T10:00:00Z">'
        self.assertEqual(page_date(page, "https://www.eu-startups.com/2026/12/byohm-raises/"), "2026-12-15")


if __name__ == "__main__":
    unittest.main()
