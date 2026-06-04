from __future__ import annotations

import unittest

from repo_graph_pack.methods.observation_masking import (
    ObservationMaskMode,
    mask_observation_text,
    masking_runtime_hints,
)


class ObservationMaskingTest(unittest.TestCase):
    def test_head_tail_mode_truncates_and_keeps_marker(self) -> None:
        masked = mask_observation_text(
            text="abcdefghijklmnopqrstuvwxyz" * 4,
            limit_chars=32,
            mode=ObservationMaskMode.HEAD_TAIL,
        )
        self.assertTrue(masked.was_truncated)
        self.assertIn("truncated", masked.text)
        self.assertLessEqual(masked.returned_chars, len(masked.text))

    def test_head_mode_keeps_prefix_only(self) -> None:
        masked = mask_observation_text(
            text="abcdefghijklmnopqrstuvwxyz",
            limit_chars=12,
            mode=ObservationMaskMode.HEAD,
        )
        self.assertTrue(masked.was_truncated)
        self.assertTrue(masked.text.startswith("abc"))

    def test_runtime_hints_match_expected_contract(self) -> None:
        hints = masking_runtime_hints(2048, ObservationMaskMode.HEAD)
        self.assertEqual(hints["observation_limit_chars"], 2048)
        self.assertEqual(hints["observation_mask_mode"], "head")


if __name__ == "__main__":
    unittest.main()
