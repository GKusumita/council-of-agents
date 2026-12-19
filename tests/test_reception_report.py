"""In-memory PDF checks, including row continuation and untrusted caller text."""
from concurrent.futures import ThreadPoolExecutor
import re
import unittest
from unittest.mock import patch

from reportlab import rl_config

from receptionist.report import daily_pdf


def sample(**fields):
    row = dict(time="09:31", phone="+919000000001", name="Amit", need="Family photos",
               status="Owner needed", question="Can we book Sunday?", resolution="")
    row.update(fields)
    return row


def report(*rows):
    return dict(business="Mango Tree Studio", day="2026-12-15", calls=len(rows),
                qualified=len(rows), escalated=len(rows),
                resolved=sum(row["status"] == "Resolved" for row in rows), rows=list(rows))


class DailyPDF(unittest.TestCase):
    def setUp(self):
        # Inspect stable ASCII labels in uncompressed PDF streams without a reader dependency.
        self.enterContext(patch.object(rl_config, "pageCompression", 0))

    def test_zero_calls_is_a_complete_single_page(self):
        pdf = daily_pdf(report())
        self.assertTrue(pdf.startswith(b"%PDF-") and pdf.rstrip().endswith(b"%%EOF"))
        self.assertIn(b"No missed calls", pdf)
        self.assertIn(b"15 December 2026", pdf)
        self.assertIn(b"Page 1", pdf)
        self.assertNotIn(b"Page 2", pdf)

    def test_customer_text_cannot_create_markup(self):
        row = sample(name="जय & ವಿದ್ಯಾ", need='<img src="does-not-exist" />',
                     question="₹2,500? \0 <b>test</b> 😀", status="Resolved", resolution="Booked")
        pdf = daily_pdf(report(row))
        self.assertIn(b"does-not-", pdf)
        self.assertIn(b"2,500?", pdf)
        self.assertIn(b"+919000000001", pdf)
        self.assertIn(b"No owner", pdf)
        self.assertNotIn(b"/Subtype /Image", pdf)

    def test_multipage_report_repeats_header_without_losing_rows(self):
        pdf = daily_pdf(report(*(sample() for _ in range(42))))
        pages = len(re.findall(rb"/Type\s*/Page\b", pdf))
        self.assertGreater(pages, 1)
        self.assertEqual(pdf.count(b"(Caller)"), pages)
        self.assertEqual(pdf.count(b"(09:31)"), 42)
        self.assertEqual(pdf.count(b"Times in IST"), pages)

    def test_max_length_unbroken_text_continues_on_another_page(self):
        pdf = daily_pdf(report(sample(status="Resolved", need="W" * 500,
                                      question="W" * 500, resolution="W" * 480 + " 981231")))
        self.assertIn(b"Page 2", pdf)
        self.assertIn(b"981231", pdf)

    def test_simultaneous_archive_and_download_stay_separate(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            first, second = pool.map(daily_pdf, [report(sample()), report(sample(phone="+919000000002"))])
        self.assertIn(b"+919000000001", first)
        self.assertNotIn(b"+919000000001", second)
        self.assertIn(b"+919000000002", second)
