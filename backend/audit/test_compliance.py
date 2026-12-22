from unittest import TestCase

from configurations.masking import mask_lines

from .compliance import Verdict, assess


class ComplianceTests(TestCase):
    def test_no_implicit_result_or_raw_configuration(self):
        self.assertEqual(assess(1, mask_lines(["hostname demo"])), [])
        with self.assertRaises(TypeError):
            assess(1, b"hostname demo")

    def test_blocked_input_stays_unknown(self):
        class Example:
            code = "test"
            revision = 1

            def evaluate(self, lines):
                return Verdict.PASS

        self.assertEqual(assess(1, None, (Example(),))[0].verdict, Verdict.UNKNOWN)
