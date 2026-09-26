import unittest

from ryzhuk_os.real_training import RealLoRAAdapter, make_adapter, real_available


@unittest.skipUnless(real_available(), "torch/peft non installati")
class TestRealTraining(unittest.TestCase):
    def test_real_lora_applies_and_trains_a_tiny_model(self):
        import torch
        import torch.nn as nn

        class TinyModel(nn.Module):
            def __init__(self):
                super().__init__()
                self.linear_in = nn.Linear(8, 16)
                self.linear_out = nn.Linear(16, 1)

            def forward(self, x):
                return self.linear_out(torch.relu(self.linear_in(x)))

        base = TinyModel()
        adapter = RealLoRAAdapter()
        peft_model = adapter.apply_lora(
            base, r=4, alpha=8, target_modules=("linear_in", "linear_out")
        )
        self.assertGreater(adapter.trainable_params(peft_model), 0)

        optimizer = torch.optim.Adam(peft_model.parameters(), lr=1e-3)
        criterion = nn.MSELoss()
        x = torch.randn(4, 8)
        y = torch.randn(4, 1)
        loss = adapter.train_step(peft_model, optimizer, criterion, x, y)
        self.assertIsInstance(loss, float)


class TestAdapterFactory(unittest.TestCase):
    def test_make_adapter_returns_a_lora_adapter_when_available(self):
        adapter = make_adapter("lora")
        if real_available():
            self.assertIsInstance(adapter, RealLoRAAdapter)
        else:
            from ryzhuk_os.training import FixtureAdapter

            self.assertIsInstance(adapter, FixtureAdapter)


if __name__ == "__main__":
    unittest.main()
