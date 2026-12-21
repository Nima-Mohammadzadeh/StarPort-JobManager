"""V3.4.3: the proof says which colored ribbon it prints with (Print Color), so Job Manager can set the ribbon."""
import unittest
from pathlib import Path

import label_specs
import proof_handoff

TEMPLATE = Path(__file__).resolve().parent.parent / 'templates' / 'Proof_Template.pdf'
BRIDGE = Path(__file__).resolve().parent / 'web' / 'label-spec' / 'label_spec_bridge.js'


class PrintColor(unittest.TestCase):
    def test_template_has_a_print_color_field(self):
        from pypdf import PdfReader          # the bundled copy, loaded by the app modules above
        self.assertIn('Print Color', PdfReader(str(TEMPLATE)).get_fields())

    def test_builder_fills_it_and_a_replacement_carries_it_over(self):
        self.assertIn('Print Color', label_specs.TEMPLATE_FIELDS)
        self.assertIn('Print Color', proof_handoff.CARRY)

    def test_build_a_proof_offers_the_stocked_colors(self):
        js = BRIDGE.read_text(encoding='utf-8')
        self.assertIn('["Print Color", "pl-color"', js)
        for c in ('Blue', 'Silver', 'Gold', 'Red', 'White'):
            self.assertIn(f'"{c}"', js)


if __name__ == '__main__':
    unittest.main()
