"""Parse tests for every adapter, using payloads shaped like each service's documented responses."""
import json
import pathlib
import tempfile
import unittest

from radar import classify, detect, http, verify
from radar.adapters import ats, boards, search

classify.set_profile(json.loads((pathlib.Path(__file__).parent.parent / "config" / "filters.json").read_text()))
DESC = "Senior product designer for our SaaS platform, Figma, design systems. " * 8


def fixtures(d):
    tmp = pathlib.Path(tempfile.mkdtemp())
    m = {}
    for i, (k, v) in enumerate(d.items()):
        p = tmp / f"{i}"
        p.write_text(v if isinstance(v, str) else json.dumps(v))
        m[k] = str(p)
    http.FIXTURES = m


class Adapters(unittest.TestCase):
    def tearDown(self):
        http.FIXTURES = None

    def test_workable(self):
        fixtures({"apply.workable.com/api/v1/widget/accounts/acme": {"name": "Acme Ltd", "jobs": [
            {"title": "Product Designer", "shortcode": "AB1", "employment_type": "Full-time", "telecommuting": True, "url": "https://apply.workable.com/acme/j/AB1/",
             "published_on": "2026-11-20", "country": "Hungary", "city": "Budapest", "locations": [{"country": "Hungary", "city": "Budapest"}], "description": DESC},
            {"title": "Accountant", "url": "x"}]}})
        jobs = ats.workable("acme", "Acme")
        self.assertEqual(len(jobs), 1)
        self.assertEqual((jobs[0]["company"], jobs[0]["locations"][0], jobs[0]["remote_flag"]), ("Acme Ltd", "Budapest, Hungary", True))

    def test_recruitee(self):
        fixtures({"acme.recruitee.com/api/offers": {"offers": [{"title": "Senior UX Designer", "careers_url": "https://acme.recruitee.com/o/ux", "location": "Remote",
            "country_code": "NL", "remote": True, "employment_type_code": "fulltime", "published_at": "2026-11-01 10:00:00 UTC", "description": "<p>x</p>"}]}})
        j = ats.recruitee("acme", "Acme")[0]
        self.assertEqual((j["workplace_hint"], j["posted"], j["geo_hint"]), ("remote", "2026-11-01", ["Netherlands"]))

    def test_personio(self):
        xml = """<?xml version="1.0" encoding="UTF-8"?><workzag-jobs><position><id>123</id><subcompany>Acme GmbH</subcompany><office>Berlin</office>
        <additionalOffices><office>Remote</office></additionalOffices><name>Product Designer (m/w/d)</name><jobDescriptions><jobDescription><name>About</name>
        <value><![CDATA[<p>Design things</p>]]></value></jobDescription></jobDescriptions><employmentType>permanent</employmentType><schedule>full-time</schedule>
        <seniority>experienced</seniority><createdAt>2026-11-10T09:00:00+00:00</createdAt></position></workzag-jobs>"""
        fixtures({"acme.jobs.personio.de/xml": xml})
        j = ats.personio("acme|de", "Acme")[0]
        self.assertEqual((j["title"], j["company"], j["locations"]), ("Product Designer", "Acme GmbH", ["Berlin", "Remote"]))
        self.assertIn("/job/123", j["url"])

    def test_smartrecruiters(self):
        fixtures({"postings/abc": {"postingUrl": "https://jobs.smartrecruiters.com/Acme/abc", "jobAd": {"sections": {"jobDescription": {"text": "<p>Do design</p>"}}}},
                  "companies/Acme/postings?q=designer": {"content": [{"id": "abc", "name": "Senior Product Designer", "releasedDate": "2026-11-18T00:00:00.000Z",
                      "location": {"city": "Lisbon", "country": "pt", "remote": False, "fullLocation": "Lisbon, Portugal"}, "company": {"name": "Acme"},
                      "typeOfEmployment": {"label": "Full-time"}}]}})
        j = ats.smartrecruiters("Acme", "Acme")[0]
        self.assertEqual((j["url"], j["geo_hint"], j["description"]), ("https://jobs.smartrecruiters.com/Acme/abc", ["Portugal"], "Do design"))

    def test_bamboohr_breezy_workday(self):
        fixtures({"acme.bamboohr.com/careers/7/detail": {"result": {"jobOpening": {"description": "<p>x</p>"}}},
                  "acme.bamboohr.com/careers/list": {"result": [{"id": 7, "jobOpeningName": "UX Designer", "atsLocation": {"country": "Hungary", "city": "Budapest"},
                      "isRemote": None, "locationType": "2", "employmentStatusLabel": "Full-Time"}]},
                  "acme.breezy.hr/json": [{"name": "Product Designer", "url": "https://acme.breezy.hr/p/1", "published_date": "2026-11-02T00:00:00Z",
                      "type": {"name": "Contract"}, "location": {"name": "Remote", "is_remote": True, "country": {"name": "Spain"}}}],
                  "wday/cxs/acme/Careers/job/": {"jobPostingInfo": {"jobDescription": "<p>x</p>", "location": "Budapest", "timeType": "Full time",
                      "remoteType": "Hybrid", "startDate": "2026-11-15", "country": {"descriptor": "Hungary"}}},
                  "wday/cxs/acme/Careers/jobs": {"jobPostings": [{"title": "Senior Product Designer", "externalPath": "/job/Budapest/Senior-Product-Designer_R1",
                      "locationsText": "Budapest", "postedOn": "Posted 3 Days Ago"}]}})
        self.assertEqual(ats.bamboohr("acme", "Acme")[0]["workplace_hint"], "hybrid")
        self.assertEqual(ats.breezy("acme", "Acme")[0]["emp_hint"], ["Contract"])
        w = ats.workday("acme|wd3|Careers", "Acme")[0]
        self.assertEqual((w["url"], w["workplace_hint"]), ("https://acme.wd3.myworkdayjobs.com/Careers/job/Budapest/Senior-Product-Designer_R1", "Hybrid"))

    def test_aggregators(self):
        fixtures({"remoteok.com/api": [{"legal": "x"}, {"position": "Senior Product Designer", "company": "Acme", "location": "Europe", "url": "https://remoteok.com/1",
                      "date": "2026-11-20T00:00:00+00:00", "description": "x", "tags": ["design"]}],
                  "himalayas.app": {"jobs": [{"title": "Product Designer", "companyName": "Acme", "locationRestrictions": [], "timezoneRestrictions": [-1, 0, 1, 2, 3],
                      "pubDate": 1763600000, "applicationLink": "https://himalayas.app/j/1", "employmentType": "Full Time", "seniority": ["Senior"]}]},
                  "arbeitnow.com": {"data": [{"title": "UX Designer (m/w/d)", "company_name": "Acme", "url": "https://arbeitnow.com/1", "remote": False,
                      "location": "Berlin", "created_at": 1763600000, "job_types": ["full time"]}], "links": {"next": None}},
                  "jobicy.com": {"jobs": [{"jobTitle": "Lead Product Designer", "companyName": "Acme", "url": "https://jobicy.com/1", "jobGeo": "EMEA",
                      "pubDate": "2026-11-21 10:00:00", "jobType": ["Full-Time"]}]},
                  "workingnomads.com": [{"title": "Product Designer", "company_name": "Acme", "url": "https://workingnomads.com/1", "location": "Anywhere", "pub_date": "2026-11-20"}]})
        for fn, url in [(boards.remoteok, "https://remoteok.com/api"), (boards.himalayas, "https://himalayas.app/jobs/api?limit=100"),
                        (boards.arbeitnow, "https://www.arbeitnow.com/api/job-board-api"), (boards.jobicy, "https://jobicy.com/api/v2/remote-jobs"),
                        (boards.workingnomads, "https://www.workingnomads.com/api/exposed_jobs/")]:
            jobs = fn({"id": "t", "url": url})
            self.assertEqual(len(jobs), 1, fn.__name__)
        h = boards.himalayas({"id": "t", "url": "https://himalayas.app/jobs/api?limit=100"})[0]
        self.assertIn("CET +/- 2", h["description"])

    def test_rss_wp_job_manager(self):
        feed = """<?xml version="1.0"?><rss version="2.0" xmlns:job_listing="https://wpjobmanager.com"><channel><item><title>Senior Product Designer</title>
        <link>https://euremotejobs.com/job/1</link><pubDate>Fri, 20 Nov 2026 09:00:00 +0000</pubDate><job_listing:company>Acme</job_listing:company>
        <job_listing:location>Remote, Europe</job_listing:location><job_listing:job_type>Full Time</job_listing:job_type><description>Do design &amp; things</description></item></channel></rss>"""
        fixtures({"euremotejobs.com": feed})
        j = boards.rss({"id": "eu", "url": "https://euremotejobs.com/?feed=job_feed"})[0]
        self.assertEqual((j["company"], j["locations"], j["posted"]), ("Acme", ["Remote, Europe"], "2026-11-20"))

    def test_resolve(self):
        self.assertEqual(boards.resolve_adapter({"url": "https://jobs.lever.co/acme", "adapter": "auto"}), ("board", "lever:acme"))
        self.assertEqual(boards.resolve_adapter({"url": "https://remotive.com/api/x", "adapter": "auto"})[0], "remotive")
        self.assertEqual(boards.resolve_adapter({"url": "https://foo.org/feed/", "adapter": "auto"})[0], "rss")
        self.assertEqual(boards.resolve_adapter({"url": "https://foo.org/jobs", "adapter": "auto"})[0], "generic")


class LinkTitles(unittest.TestCase):
    def test_clean(self):
        self.assertEqual(boards._clean_link_title("🇩🇰 København, DK Senior Product Designer - Twoday"), ("Senior Product Designer", "Twoday", "København, DK"))
        t, c, l = boards._clean_link_title("Pika is hiring for a position of Senior Product Designer in Palo Alto, CA")
        self.assertEqual((t, c, l), ("Senior Product Designer", "Pika", "Palo Alto, CA"))
        self.assertEqual(boards._company_from_url("https://4dayweek.io/job/senior-product-designer-at-nexus-mods-ae641807"), "Nexus Mods")
        self.assertEqual(boards._company_from_url("https://www.remoterocketship.com/publicjobs/company/kettle/jobs/x"), "Kettle")


class Detect(unittest.TestCase):
    def tearDown(self):
        http.FIXTURES = None

    def test_urls(self):
        p = detect.parse_ats_url
        self.assertEqual(p("https://job-boards.greenhouse.io/figma/jobs/123"), "greenhouse:figma")
        self.assertEqual(p("https://job-boards.eu.greenhouse.io/dept/jobs/1"), "greenhouse-eu:dept")
        self.assertEqual(p("https://boards.greenhouse.io/embed/job_board?for=acme"), "greenhouse:acme")
        self.assertEqual(p("https://jobs.ashbyhq.com/ecosia.org/abc"), "ashby:ecosia.org")
        self.assertEqual(p("https://jobs.eu.lever.co/acme/1"), "lever-eu:acme")
        self.assertEqual(p("https://apply.workable.com/meridia/j/ABC/"), "workable:meridia")
        self.assertEqual(p("https://fairphone.jobs.personio.com/"), "personio:fairphone|com")
        self.assertEqual(p("https://cloudera.wd5.myworkdayjobs.com/External_Career/job/x"), "workday:cloudera|wd5|External_Career")
        self.assertEqual(p("https://cloudera.wd5.myworkdayjobs.com/en-US/External_Career/job/x"), "workday:cloudera|wd5|External_Career")
        self.assertIsNone(p("https://www.example.com/careers"))

    def test_detect_from_page(self):
        fixtures({"acme.test/careers": '<html><iframe src="https://jobs.ashbyhq.com/acme/embed"></iframe></html>',
                  "acme.test": '<html><a href="/careers">Careers</a></html>'})
        self.assertEqual(detect.detect_company({"name": "Acme", "site": "https://acme.test"}), ("ashby:acme", "page"))

    def test_probe(self):
        fixtures({"boards-api.greenhouse.io/v1/boards/zetacorp": {"name": "Zeta Corp"}, "zetacorp.test": "<html>nothing</html>"})
        self.assertEqual(detect.detect_company({"name": "Zeta Corp", "site": "https://zetacorp.test"}), ("greenhouse:zetacorp", "probe"))


class SearchAndVerify(unittest.TestCase):
    def tearDown(self):
        http.FIXTURES = None

    def test_to_job(self):
        k, j = search.to_job({"title": "Acme hiring Senior Product Designer in Budapest, Hungary | LinkedIn", "url": "https://www.linkedin.com/jobs/view/123?x=1", "snippet": "s"})
        self.assertEqual((k, j["company"], j["title"], j["locations"]), (None, "Acme", "Senior Product Designer", ["Budapest, Hungary"]))
        for title, want in (("Mobile UI Designer at BJAK — Greater Dublin", ("BJAK", "Mobile UI Designer", ["Greater Dublin"])),
                            ("UI/UX Designer at Netrolynx AI — United States - Jobs", ("Netrolynx AI", "UI/UX Designer", ["United States"])),
                            ("UX Designer at Twine | LinkedIn", ("Twine", "UX Designer", []))):
            j = search.to_job({"title": title, "url": "https://www.linkedin.com/jobs/view/1", "snippet": ""})[1]
            self.assertEqual((j["company"], j["title"], j["locations"]), want)
        k, j = search.to_job({"title": "Product Designer - Acme", "url": "https://jobs.ashbyhq.com/acme/1"})
        self.assertEqual((k, j), ("ashby:acme", None))

    def test_verify(self):
        fixtures({"closed.test": "<html><h1>This job is no longer available</h1></html>",
                  "open.test": '<html><script type="application/ld+json">{"@type":"JobPosting","title":"Product Designer","hiringOrganization":{"name":"Acme"},'
                               '"validThrough":"2099-01-01","jobLocation":{"address":{"addressLocality":"Budapest","addressCountry":"HU"}}}</script></html>',
                  "expired.test": '<html><script type="application/ld+json">{"@type":"JobPosting","title":"Product Designer","validThrough":"2020-01-01"}</script></html>'})
        self.assertEqual(verify.check({"url": "https://closed.test/job/1/x"})[0], "closed")
        live, fill = verify.check({"url": "https://open.test/jobs/1/x"})
        self.assertEqual((live, fill.get("company")), ("page live", "Acme"))
        self.assertEqual(verify.check({"url": "https://expired.test/jobs/1/x"})[0], "closed")

    def test_deep_research_personio_and_apply_questions(self):
        job_html = ('<html><script type="application/ld+json">{"@type":"JobPosting","title":"(Senior) Product Designer (m/f/d)",'
                    '"hiringOrganization":{"name":"1KOMMA5°"},"description":"You work remotely (Germany-wide), with offices in Hamburg, Berlin or Munich.",'
                    '"jobLocation":[{"address":{"addressLocality":"Hamburg","addressCountry":"DE"}},{"address":{"addressLocality":"Berlin","addressCountry":"DE"}}]}</script>'
                    '<script>var err="This job is no longer available";</script></html>')
        apply_html = ('<html><form><label>First name*</label>'
                      '<label class="form-label">Are you already living in Germany or are you in the process of moving to Germany within the next 3 months?*</label></form></html>')
        fixtures({"1komma5grad.jobs.personio.com/job/2619626/apply": apply_html,
                  "1komma5grad.jobs.personio.com/job/2619626": job_html})
        live, fill = verify.check({"url": "https://1komma5grad.jobs.personio.com/job/2619626"})
        self.assertEqual(live, "page live")
        self.assertEqual(fill["company"], "1KOMMA5°")
        self.assertIn("Germany-wide", fill["description"])
        self.assertEqual(fill["screening_questions"],
                         ["Are you already living in Germany or are you in the process of moving to Germany within the next 3 months?"])

    def test_deep_research_greenhouse_ashby_and_plain_html(self):
        gh = {"title": "Senior Product Designer", "location": {"name": "Remote, UK"}, "offices": [{"name": "London"}],
              "content": "<p>Design great things for UK customers.</p>",
              "questions": [{"label": "First Name"}, {"label": "Are you legally authorized to work in the United Kingdom?"}]}
        ashby_html = ('<html><script>window.__appData = {"organization":{"name":"AshCo"},"posting":{"locationName":"Berlin, Germany",'
                      '"workplaceType":"Hybrid","isRemote":false,"descriptionPlain":"Own design systems in Berlin.",'
                      '"applicationForm":{"sections":[{"fields":[{"field":{"title":"Do you currently reside in Germany?"}}]}]}}};</script></html>')
        plain_html = ('<html><nav>Home Jobs</nav><main><h1>Product Designer</h1><p>' + ("Design B2B tools remotely within France. " * 15) +
                      '</p><label>Are you currently living in France?</label></main></html>')
        agg_html = '<html><body><a href="https://boards-api.greenhouse.io/x">x</a><a href="https://job-boards.greenhouse.io/ghco/jobs/99">Apply now</a></body></html>'
        fixtures({
            "boards-api.greenhouse.io/v1/boards/ghco/jobs/99": gh,
            "jobs.ashbyhq.com/ashco/11111111-2222-3333-4444-555555555555": ashby_html,
            "plain.example/jobs/1/pd": plain_html,
            "uxjobs.io/jobs/99": agg_html,
        })
        live, fill = verify.check({"url": "https://job-boards.greenhouse.io/ghco/jobs/99"})
        self.assertEqual(live, "page live")
        self.assertIn("Are you legally authorized to work in the United Kingdom?", fill["screening_questions"])

        live, fill = verify.check({"url": "https://jobs.ashbyhq.com/ashco/11111111-2222-3333-4444-555555555555"})
        self.assertEqual((live, fill["company"], fill["workplace_hint"]), ("page live", "AshCo", "hybrid"))
        self.assertEqual(fill["screening_questions"], ["Do you currently reside in Germany?"])

        live, fill = verify.check({"url": "https://plain.example/jobs/1/pd"})
        self.assertEqual(live, "page live")
        self.assertIn("remotely within France", fill["description"])
        self.assertEqual(fill["screening_questions"], ["Are you currently living in France?"])

        # Aggregator page hops to the real Greenhouse posting + screening questions
        live, fill = verify.check({"url": "https://uxjobs.io/jobs/99"})
        self.assertEqual(live, "page live")
        self.assertIn("Are you legally authorized to work in the United Kingdom?", fill["screening_questions"])



class BoardReaders(unittest.TestCase):
    """Fallbacks for boards whose pages are built by JavaScript, and the reason recorded when a board gives nothing."""
    def tearDown(self):
        http.FIXTURES = None
        boards.DIAG.clear()

    def test_job_card_links(self):
        card = ('<a href="/jobs/senior-product-designer-kit-9283"><span>10 days ago</span><h3>Senior Product Designer - Product Growth</h3>'
                '<p>Kit</p><span>10 days ago</span><span>Anywhere in the World</span><span>$172,000</span></a>'
                '<a href="/jobs/x"><span>🇩🇰</span><span>København, DK</span> <b>Senior UX Designer</b> <i>Twoday</i></a>'
                '<a href="https://1komma5grad.jobs.personio.com/job/2619626"><h3>(Senior) Product Designer - 1KOMMA5°</h3>'
                '<span>🌍 Multiple locations</span><span>Remote</span></a>')
        jobs = boards.links_jobs(card, "https://board.example/remote-design-jobs", {"id": "rw"})
        self.assertEqual([(j["title"], j["company"]) for j in jobs],
                         [("Senior Product Designer - Product Growth", "Kit"), ("Senior UX Designer", "Twoday"),
                          ("(Senior) Product Designer", "1KOMMA5°")])
        self.assertEqual(jobs[0]["posted"], boards.posted_from_ago("10 days ago"))
        self.assertNotIn("$", jobs[0]["title"] + jobs[0]["company"])

    def test_sitemap_board(self):
        smap = ('<urlset><url><loc>https://board.example/opportunity/1-digital-design-lead-at-vital-strategies</loc><changefreq>daily</changefreq><lastmod>2026-11-26T02:14:37+00:00</lastmod></url>'
                '<url><loc>https://board.example/opportunity/2-pr-officer-at-comic-relief</loc><lastmod>2026-11-26</lastmod></url>'
                '<url><loc>https://board.example/opportunity/3-senior-product-designer-at-old-co</loc><lastmod>2020-01-01</lastmod></url></urlset>')
        page = ('<script type="application/ld+json">{"@type":"JobPosting","title":"Digital Design Lead with Vital Strategies | Escape The City",'
                '"hiringOrganization":{"name":"Vital Strategies"},"datePosted":"2002-03-05"}</script>')
        fixtures({"board.example/sitemap.xml": smap, "1-digital-design-lead": page, "robots.txt": "User-agent: *\nDisallow:"})
        jobs = boards.sitemap({"id": "etc", "sitemap": "https://board.example/sitemap.xml", "match": "/opportunity/", "days": 3650})
        self.assertEqual([(j["title"], j["company"], j["posted"][:10]) for j in jobs], [("Digital Design Lead", "Vital Strategies", "2026-11-26")])

    def test_wordpress_job_feed(self):
        page = '<html><head><link rel="stylesheet" href="/wp-content/themes/x.css"></head><body><div id="app"></div></body></html>'
        feed = ('<?xml version="1.0"?><rss xmlns:job_listing="https://wpjobmanager.com"><channel><item><title>Product Designer</title>'
                '<link>https://veg.example/job/pd/</link><job_listing:company>Oatly</job_listing:company>'
                '<job_listing:location>Remote</job_listing:location><pubDate>Mon, 23 Nov 2026 10:00:00 +0000</pubDate></item></channel></rss>')
        fixtures({"feed=job_feed": feed, "veg.example": page})
        jobs = boards.generic({"id": "veg", "url": "https://veg.example/remote-jobs/"})
        self.assertEqual((jobs[0]["company"], jobs[0]["url"]), ("Oatly", "https://veg.example/job/pd/"))
        self.assertEqual(boards.DIAG["veg"]["via"], "wordpress feed")

    def test_reasons(self):
        fixtures({"blocked.example": "<html><title>Just a moment...</title><body>Checking your browser</body></html>"})
        self.assertEqual(boards.generic({"id": "b", "url": "https://blocked.example/jobs"}), [])
        self.assertEqual(boards.DIAG["b"]["reason"], "blocked")
        fixtures({"spa.example": '<html><body><div id="root"></div><script src="/main.js"></script></body></html>', "main.js": "console.log(1)"})
        boards.generic({"id": "s", "url": "https://spa.example/jobs"})
        self.assertEqual(boards.DIAG["s"]["reason"], "needs_js")
        rows = "".join(f'<li><a href="/jobs/role-{i}">Finance Officer {i}</a> {"text " * 60}</li>' for i in range(8))
        fixtures({"plain.example": f"<html><body><ul>{rows}</ul></body></html>"})
        boards.generic({"id": "p", "url": "https://plain.example/jobs"})
        self.assertEqual(boards.DIAG["p"]["reason"], "no_match")

    def test_roundup(self):
        index = '<a href="/blog/tech-good-jobs-2026-11-11/">old</a><a href="/blog/tech-good-jobs-2026-11-18/">new</a><a href="/about/">x</a>'
        post = ('<h2>Remote</h2>'
                '<h3>Select locations: <a href="https://wikimediafoundation.org/jobs/">https://wikimediafoundation.org/jobs/</a> '
                '<a href="https://job-boards.greenhouse.io/wikimedia/jobs/8319366">Senior UX Designer</a></h3>'
                '<p><a href="https://wikimediafoundation.org">Wikimedia Foundation</a> is the nonprofit that hosts Wikipedia.</p>'
                '<h3>Select locations <a href="https://job-boards.greenhouse.io/wikimedia/jobs/1">Senior SRE</a></h3><p>Wikimedia Foundation is ...</p>'
                '<h2>Netherlands</h2>'
                '<h3>The Hague, Netherlands <a href="https://ejst.fa.em3.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/job/1809">UX Design\n Senior Specialist</a></h3>'
                '<p><a href="https://ibo.org">International Baccalaureate</a> offers ...</p>'
                '<a href="https://jessica.tech/about/">me</a>')
        fixtures({"tech-good-jobs-2026-11-18": post, "tech-good-jobs-2026-11-11": "<p>none</p>", "jessica.tech/blog/": index})
        boards.BOARD_LINKS.clear()
        jobs = boards.roundup({"id": "jt", "url": "https://jessica.tech/blog/", "post_pattern": r"tech-good-jobs-\d{4}", "posts": 2})
        self.assertEqual([(j["title"], j["company"]) for j in jobs],
                         [("Senior UX Designer", "Wikimedia Foundation"), ("UX Design Senior Specialist", "International Baccalaureate")])
        self.assertEqual(jobs[1]["locations"], ["The Hague, Netherlands"])
        from radar import detect
        self.assertEqual({detect.parse_ats_url(u) for u, _ in boards.BOARD_LINKS} - {None},
                         {"greenhouse:wikimedia", "oracle:ejst.fa.em3.oraclecloud.com|CX_1"})

    def test_oracle(self):
        from radar.adapters import ats
        data = {"items": [{"requisitionList": [
            {"Id": "1809", "Title": "UX Design Senior Specialist", "PrimaryLocation": "The Hague, Netherlands", "PostedDate": "2026-11-10",
             "WorkplaceTypeCode": "ORA_HYBRID", "PrimaryLocationCountry": "NL"},
            {"Id": "1792", "Title": "Engineering Manager", "PrimaryLocation": "Cardiff"}]}]}
        fixtures({"recruitingCEJobRequisitions": data})
        jobs = ats.fetch_board("oracle:ejst.fa.em3.oraclecloud.com|CX_1", "International Baccalaureate")
        self.assertEqual([(j["title"], j["url"]) for j in jobs],
                         [("UX Design Senior Specialist", "https://ejst.fa.em3.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/job/1809")])

    def test_algolia_json_api_and_custom_recruitee(self):
        html_80k = '<script>window.__cfg={algoliaApplicationId:"W6KM1UDIB3",algoliaApiKey:"d1d7f2c8696e7b36837d5ed337c4a319",algoliaJobsIndex:"jobs_prod"}</script>'
        algolia_res = {"hits": [
            {"title": "Senior Product Designer", "company_name": "GoodOrg", "url_external": "https://job-boards.greenhouse.io/goodorg/jobs/1",
             "card_locations": ["Remote, Europe"], "tags_location_type": ["Remote"], "posted_at": 1763600000, "description": "Design climate tools."},
            {"title": "Policy Analyst", "company_name": "GoodOrg", "url_external": "https://goodorg.test/2"},
        ]}
        dr_res = {"status": "Success", "jobs": [
            {"position": "UX/UI Designer", "organization": "RightsLab", "location": "Remote (Worldwide)",
             "url": "https://rightslab.org/jobs/ux", "created_at": "2026-12-01"},
            {"position": "Legal Counsel", "organization": "RightsLab", "url": "https://rightslab.org/jobs/law"},
        ]}
        gp_html = '<html><body><script>var cfg={"atsHost":"recruitee.com"};</script></body></html>'
        gp_offers = {"offers": [
            {"title": "Lead Product Designer", "company_name": "Greenpeace", "careers_url": "https://workfor.international.greenpeace.org/o/lead-pd",
             "location": "Amsterdam, Netherlands", "remote": True, "description": "<p>Design advocacy platforms.</p>"}
        ]}
        fixtures({
            "W6KM1UDIB3-dsn.algolia.net/1/indexes/jobs_prod/query": algolia_res,
            "jobs.80000hours.org": html_80k,
            "jobboard.digitalrights.community/api/jobs": dr_res,
            "workfor.international.greenpeace.org/api/offers/": gp_offers,
            "workfor.international.greenpeace.org": gp_html,
        })
        j80 = boards.algolia({"id": "80000hours", "url": "https://jobs.80000hours.org/?query=designer"})
        self.assertEqual([(j["title"], j["company"], j["workplace_hint"]) for j in j80],
                         [("Senior Product Designer", "GoodOrg", "remote")])
        jdr = boards.json_api({"id": "digitalrights", "url": "https://digitalrights.community/",
                               "api_url": "https://jobboard.digitalrights.community/api/jobs"})
        self.assertEqual([(j["title"], j["company"]) for j in jdr], [("UX/UI Designer", "RightsLab")])
        jgp = boards.generic({"id": "greenpeace", "name": "Greenpeace", "url": "https://workfor.international.greenpeace.org"})
        self.assertEqual([(j["title"], j["company"]) for j in jgp], [("Lead Product Designer", "Greenpeace")])


class SearchFinds(unittest.TestCase):
    def test_single_ads_only(self):
        from radar.adapters import search
        ok = search.to_job({"url": "https://uxwork.nl/job/finom", "title": "Senior Product Designer Job Opening at Finom", "snippet": ""})[1]
        self.assertEqual((ok["title"], ok["company"]), ("Senior Product Designer", "Finom"))
        for title, url in (("2523 Remote Product Designer Jobs", "https://www.woodyjobs.com/remote"),
                           ("Senior Product Designer jobs in Remote", "https://uk.indeed.com/q"),
                           ("New on uiuxjobsboard.com: Senior Product Designer", "https://www.instagram.com/p/x")):
            self.assertIsNone(search.to_job({"url": url, "title": title, "snippet": ""})[1], title)


class Stapply(unittest.TestCase):
    def tearDown(self):
        http.FIXTURES = None

    def test_snapshot_rows(self):
        try:
            import duckdb
        except ImportError:
            self.skipTest("duckdb not installed")
        import os, tempfile
        from radar.adapters import stapply
        path = os.path.join(tempfile.mkdtemp(), "all.parquet")
        con = duckdb.connect()
        con.execute("""CREATE TABLE j AS SELECT * FROM (VALUES
            ('Senior Product Designer', 'Acme', 'https://job-boards.greenhouse.io/acme/jobs/1', 'Budapest, Hungary', 'HU', false, 'hybrid', '2026-11-25', 'greenhouse', '<p>Figma, design systems</p>'),
            ('Product Designer', 'Bolt', 'https://jobs.lever.co/bolt/2', 'Austin, TX', 'US', false, 'onsite', '2026-11-25', 'lever', 'x'),
            ('UX Designer', 'Remote Co', 'https://remoteok.com/remote-jobs/3', 'Remote', NULL, true, 'remote', '2026-11-26', 'remoteok', 'y'),
            ('Account Executive', 'Acme', 'https://job-boards.greenhouse.io/acme/jobs/4', 'Berlin', 'DE', false, 'onsite', '2026-11-25', 'greenhouse', 'z'))
            AS t(title, company, url, location, country_iso, is_remote, workplace_type, posted_at, ats_type, description)""")
        con.execute(f"COPY j TO '{path}' (FORMAT parquet)")
        jobs, stats = stapply.read({"generated_at": "2026-11-27T05:00:00Z"}, parquet=path, log=lambda *a: None)
        self.assertEqual(sorted(j["title"] for j in jobs), ["Senior Product Designer", "UX Designer"])
        self.assertEqual(stats["by_source"], {"greenhouse": 1, "remoteok": 1})
        hu = next(j for j in jobs if j["company"] == "Acme")
        self.assertEqual((hu["kind"], hu["board_key"], hu["workplace_hint"]), ("ats", "stapply", "hybrid"))
        self.assertIn("design systems", hu["description"])

    def test_covered_boards(self):
        from radar.adapters import stapply
        fixtures({"ats-companies/greenhouse.csv": "name,slug,url\nAcme,acme,https://job-boards.greenhouse.io/acme\n",
                  "ats-companies/personio.csv": "name,slug,url\nX,xco,https://xco.jobs.personio.de\n"})
        keys = stapply.covered_boards()
        self.assertIn(stapply.norm_key("greenhouse-eu:Acme"), keys)
        self.assertIn(stapply.norm_key("personio:xco|com"), keys)


if __name__ == "__main__":
    unittest.main()
