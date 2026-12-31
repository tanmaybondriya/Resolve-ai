"""Train and evaluate with python -m ml.training.lstm_autoencoder."""

import csv
import json

import joblib
import numpy as np
import torch
from torch import nn

from backend.app.modules.logs.detector import FEATURES, OUTPUT
from ml.preprocessing.sequences import SEQUENCE_LENGTH
from ml.training.isolation_forest import evaluate


SEED = 42
HIDDEN_SIZE = 16
EPOCHS = 20
BATCH_SIZE = 64


class LSTMAutoencoder(nn.Module):
    def __init__(self, feature_count: int, hidden_size: int = HIDDEN_SIZE):
        super().__init__()
        self.encoder = nn.LSTM(feature_count, hidden_size, batch_first=True)
        self.decoder = nn.LSTM(hidden_size, hidden_size, batch_first=True)
        self.output = nn.Linear(hidden_size, feature_count)

    def forward(self, inputs: torch.Tensor) -> torch.Tensor:
        # The decoder sees only the encoder's final summary of the sequence.
        _, (hidden, _) = self.encoder(inputs)
        repeated = hidden[-1].unsqueeze(1).expand(-1, inputs.size(1), -1)
        decoded, _ = self.decoder(repeated)
        return self.output(decoded)


def train(model: LSTMAutoencoder, training: torch.Tensor) -> list[float]:
    model.train()
    optimizer = torch.optim.Adam(model.parameters(), lr=0.001)
    losses = []
    for epoch in range(EPOCHS):
        total_loss = 0.0
        for indices in torch.randperm(len(training)).split(BATCH_SIZE):
            batch = training[indices]
            optimizer.zero_grad()
            loss = nn.functional.mse_loss(model(batch), batch)
            loss.backward()
            optimizer.step()
            total_loss += loss.item() * len(batch)
        losses.append(total_loss / len(training))
        print(f"Epoch {epoch + 1:02d}/{EPOCHS}: training MSE {losses[-1]:.5f}")
    return losses


@torch.inference_mode()
def reconstruction_errors(model: LSTMAutoencoder, sequences: torch.Tensor) -> np.ndarray:
    """Score only the end minute, matching the label assigned by preprocessing."""
    model.eval()
    errors = []
    for batch in sequences.split(BATCH_SIZE):
        difference = model(batch)[:, -1, :] - batch[:, -1, :]
        errors.append(difference.square().mean(dim=1))
    scores = torch.cat(errors).numpy()
    if not np.isfinite(scores).all():
        raise ValueError("Non-finite reconstruction errors")
    return scores


def main() -> None:
    torch.manual_seed(SEED)
    torch.set_num_threads(1)
    preprocessing = joblib.load(OUTPUT / "lstm_preprocessing.joblib")
    if preprocessing["features"] != FEATURES or preprocessing["sequence_length"] != SEQUENCE_LENGTH:
        raise ValueError("Regenerate the sequence artifacts using python -m ml.preprocessing.sequences")

    with np.load(OUTPUT / "lstm_sequences.npz", allow_pickle=False) as data:
        training = torch.from_numpy(data["X_train"])
        calibration = torch.from_numpy(data["X_calibration"])
        test = torch.from_numpy(data["X_test"])
        timestamps = data["test_end"]
        scenarios = data["test_scenario"].tolist()
    for split in (training, calibration, test):
        if not len(split) or split.shape[1:] != (SEQUENCE_LENGTH, len(FEATURES)):
            raise ValueError("Expected nonempty ten-minute sequences with six features")
        if not torch.isfinite(split).all():
            raise ValueError("Invalid numeric sequence values")

    model = LSTMAutoencoder(len(FEATURES))
    losses = train(model, training)
    calibration_errors = reconstruction_errors(model, calibration)
    threshold = float(np.quantile(calibration_errors, 0.99, method="higher"))
    test_errors = reconstruction_errors(model, test)
    report = {
        "seed": SEED,
        "hidden_size": HIDDEN_SIZE,
        "batch_size": BATCH_SIZE,
        "epochs": EPOCHS,
        "training_sequences": len(training),
        "calibration_sequences": len(calibration),
        "calibration_alerts": int((calibration_errors > threshold).sum()),
        "training_mse_by_epoch": losses,
        "calibration_mean_end_mse": float(calibration_errors.mean()),
        **evaluate(scenarios, test_errors, threshold),
    }
    scaler = preprocessing["scaler"]
    torch.save({
        "torch_version": str(torch.__version__),
        "state_dict": model.state_dict(),
        "hidden_size": HIDDEN_SIZE,
        "features": FEATURES,
        "sequence_length": SEQUENCE_LENGTH,
        "window_seconds": preprocessing["window_seconds"],
        "mean": scaler.mean_.tolist(),
        "scale": scaler.scale_.tolist(),
        "threshold": threshold,
        "score_method": "last_minute_mse",
    }, OUTPUT / "lstm_autoencoder.pt")
    with (OUTPUT / "lstm_predictions.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["window_end_minute", "scenario", "end_mse", "flagged"])
        for timestamp, scenario, error in zip(timestamps, scenarios, test_errors, strict=True):
            writer.writerow([timestamp, scenario, error, int(error > threshold)])
    summary = json.dumps(report, indent=2, allow_nan=False)
    (OUTPUT / "lstm_metrics.json").write_text(summary + "\n", encoding="utf-8")
    print(summary)


if __name__ == "__main__":
    main()
