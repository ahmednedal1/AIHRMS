from pathlib import Path
from tempfile import TemporaryDirectory

from django.test import SimpleTestCase

from core.flows import HrPipelineFlow
from core.services import ResumeParser


class ResumeParserTests(SimpleTestCase):

    def test_extract_text_from_txt(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "resume.txt"
            path.write_text("Python Django PostgreSQL", encoding="utf-8")

            result = ResumeParser.extract_text(path)

            self.assertEqual(result, "Python Django PostgreSQL")

    def test_unsupported_file_type(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "resume.doc"
            path.write_text("Test", encoding="utf-8")

            with self.assertRaises(ValueError):
                ResumeParser.extract_text(path)

    def test_corrupted_pdf_raises_value_error(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "broken.pdf"
            path.write_text("not a real pdf", encoding="utf-8")

            with self.assertRaises(ValueError):
                ResumeParser.extract_text(path)


class HrPipelineFlowTests(SimpleTestCase):

    def test_combine_result_uses_expected_keys(self):
        flow = HrPipelineFlow()
        flow.state.screening_output = {"score": 85, "recommendation": "proceed"}
        flow.state.interview_output = {"technical_questions": ["Explain Django ORM."]}

        output = flow.combine_result()

        self.assertEqual(
            output,
            {
                "screening_report": {"score": 85, "recommendation": "proceed"},
                "interview_questions": {"technical_questions": ["Explain Django ORM."]},
            },
        )
