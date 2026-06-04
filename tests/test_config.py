from __future__ import annotations

import unittest

from repo_graph_pack.config import ConditionName, RunConfig, TokenBudgetConfig


class TokenBudgetConfigTest(unittest.TestCase):
    def test_section_budgets_are_derived_from_max_input(self) -> None:
        budget = TokenBudgetConfig(
            max_input_tokens=10_000,
            localization_fraction=0.2,
            excerpt_fraction=0.5,
            plan_fraction=0.1,
        )
        self.assertEqual(budget.localization_tokens, 2_000)
        self.assertEqual(budget.excerpt_tokens, 5_000)
        self.assertEqual(budget.plan_tokens, 1_000)

    def test_invalid_fraction_sum_raises(self) -> None:
        with self.assertRaises(ValueError):
            TokenBudgetConfig(
                max_input_tokens=4_000,
                localization_fraction=0.4,
                excerpt_fraction=0.4,
                plan_fraction=0.3,
            )


class RunConfigTest(unittest.TestCase):
    def test_run_label_includes_benchmark_condition_and_model(self) -> None:
        config = RunConfig(
            benchmark_name="contextbench",
            condition=ConditionName.GRAPH_PACK,
            model_name="gpt-5-mini",
        )
        self.assertEqual(config.run_label, "contextbench:graph_pack:gpt-5-mini")


if __name__ == "__main__":
    unittest.main()

