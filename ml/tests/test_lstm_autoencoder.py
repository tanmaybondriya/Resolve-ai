import unittest

import numpy as np
import torch
from torch import nn

from ml.training.lstm_autoencoder import LSTMAutoencoder, reconstruction_errors


class AutoencoderTests(unittest.TestCase):
    def test_shape_and_gradient_flow(self):
        model = LSTMAutoencoder(6)
        inputs = torch.randn(4, 10, 6)
        reconstructed = model(inputs)
        self.assertEqual(reconstructed.shape, inputs.shape)
        nn.functional.mse_loss(reconstructed, inputs).backward()
        for layer in (model.encoder, model.decoder, model.output):
            self.assertTrue(any(p.grad is not None and p.grad.abs().sum() > 0 for p in layer.parameters()))

    def test_only_final_minute_contributes_to_each_score(self):
        inputs = torch.zeros(65, 10, 6)
        inputs[:, 0, :] = 100
        inputs[-1, -1, :2] = 3
        # A zero reconstruction makes the expected last-minute MSE easy to verify.
        model = LSTMAutoencoder(6)
        with torch.no_grad():
            model.output.weight.zero_()
            model.output.bias.zero_()
        scores = reconstruction_errors(model, inputs)
        np.testing.assert_array_equal(scores, [0] * 64 + [3])
        self.assertFalse(model.training)
