"""Verify the capture-to-inference handoff without a serial receiver."""

import io
import json
from pathlib import Path
import sys
from unittest.mock import Mock

import pytest

from colocation.cli import main as colocation_cli
import run_inference as runner


def raw_trial(trial):
    trial.mkdir()
    poses = trial / "layout.csv"
    poses.write_text("pose_id,x_m,y_m\nP0,0,0\nP1,1,0\nP2,2,0\n")
    meta = dict(trial_id="demo", mono_start_ns=0, utc_start="2026-12-01T00:00:00+00:00",
                streams={"RX1": {"kind": "rx"}, "UNO": {"kind": "uno"}},
                config={"poses": str(poses)})
    (trial / "meta.json").write_text(json.dumps(meta))
    packets, cues = [], []
    for i in range(3):
        start = i * 1000
        cues.append(f"{start * 1000000}\t# POSE_EVENT,P{i},CAPTURE_START,0\n")
        for offset in range(200, 600, 50):
            ms = start + offset
            device = "A" if offset % 100 else "B"
            packets.append(f"{ms * 1000000}\tPKT,{ms},{-60 + i},6,{device}\n")
        cues.append(f"{(start + 900) * 1000000}\t# POSE_EVENT,P{i},CAPTURE_END,0\n")
    (trial / "raw_RX1.log").write_text("".join(packets))
    (trial / "raw_UNO.log").write_text("".join(cues))


def test_convert_once_and_fuse_same_window_map(tmp_path, capsys):
    trial = tmp_path / "walk with spaces"
    raw_trial(trial)
    assert runner.main([str(trial / "raw_RX1.log"), "--mode", "rssi"]) == 0
    rssi = Path(capsys.readouterr().out.splitlines()[-1])
    assert rssi.is_file()
    capture = trial / "canonical"
    assert json.loads((capture / "poses.jsonl").read_text().splitlines()[2])["x_m"] == 2
    (trial / "raw_RX1.log").unlink()
    assert runner.main([str(capture), "--mode", "fusion"]) == 0
    summary = Path(capsys.readouterr().out.splitlines()[-1])
    epoch = summary.parent / "epoch_1"
    assert (epoch / "windows.json").read_bytes() == (rssi.parent / "epoch_1/windows.json").read_bytes()
    first = json.loads((epoch / "rssi/groups.json").read_text())
    second = json.loads((epoch / "csi/groups.json").read_text())
    assert first["window_map_sha256"] == second["window_map_sha256"]
    assert "AND groups" in summary.read_text() and "OR groups" in summary.read_text()


def test_offline_three_device_fusion_reuses_pair_mode_exports(tmp_path, capsys):
    trial = tmp_path / "trio"
    raw_trial(trial)
    amplitudes = ",".join(["2"] * 52)
    packets = []
    for stop in range(3):
        for index in range(9):
            ms = stop * 1000 + 200 + index * 50
            device = "ABC"[index % 3]
            packets.append(f"{ms * 1000000}\tCSI,{ms},{-60 + stop},6,52,{device},{amplitudes}\n")
    (trial / "raw_RX1.log").write_text("".join(packets))
    capture = runner.canonical_capture(trial)
    truth = capture / "truth.jsonl"
    truth.write_text("".join(json.dumps(dict(trial_id="demo", device_id=d, group_id="1")) + "\n" for d in "ABC"))
    results = tmp_path / "runs"
    assert runner.main([str(trial), "--mode", "fusion", "--out", str(results)]) == 0
    pair_summary = Path(capsys.readouterr().out.splitlines()[-1])
    pair_epoch = pair_summary.parent / "epoch_1"
    original = (pair_epoch / "fusion.json").read_bytes()

    assert runner.main([str(trial), "--mode", "fusion-three", "--out", str(results)]) == 0
    summary = Path(capsys.readouterr().out.splitlines()[-1])
    epoch = summary.parent / "epoch_1"
    assert summary.parent.name.startswith("fusion-three_")
    assert "Experimental three-device fusion" in summary.read_text()
    assert "RSSI three-device comparison" in summary.read_text()
    for name in ("windows.json", "rssi/groups.json", "csi/groups.json"):
        assert (epoch / name).read_bytes() == (pair_epoch / name).read_bytes()
    assert (pair_epoch / "fusion.json").read_bytes() == original

    predictions = epoch / "fusion_three.json"
    result = json.loads(predictions.read_text())
    assert all(method["groups"] == [["A", "B", "C"]] for method in result["methods"].values())
    metrics = tmp_path / "metrics.json"
    evaluate = ["evaluate-fusion", "--predictions", str(predictions),
                "--truth", str(truth), "--out", str(metrics)]
    assert colocation_cli(evaluate) == 0
    report = json.loads(metrics.read_text())
    assert report["trials"]["demo"]["exact_trios"]["and"]["recovered"] == 1
    assert report["pooled_final_full"]["and"]["tp"] == 3
    assert colocation_cli(evaluate) == 2
    assert json.loads(metrics.read_text()) == report

    assert colocation_cli(["fuse-three", "--graphs", str(epoch / "rssi/groups.json"),
                           str(epoch / "csi/groups.json"), "--out", str(predictions)]) == 2
    assert json.loads(predictions.read_text()) == result


def test_missing_stream_and_partial_conversion(tmp_path, capsys):
    trial = tmp_path / "walk"
    raw_trial(trial)
    (trial / "raw_UNO.log").unlink()
    assert runner.main([str(trial), "--mode", "rssi"]) != 0
    assert "raw_UNO.log" in capsys.readouterr().err
    assert not (trial / "canonical").exists()
    (trial / "canonical").mkdir()
    assert runner.main([str(trial), "--mode", "rssi"]) != 0
    assert "capture_quality.jsonl" in capsys.readouterr().err
    assert not (trial / "results").exists()


@pytest.mark.parametrize("mode,interrupt", [(None, False), ("fusion", True), ("fusion", False)])
def test_logger_dispatch_only_after_completed_capture(tmp_path, monkeypatch, mode, interrupt):
    monkeypatch.syspath_prepend(str(runner.ROOT / "wisniff/src"))
    import templogger

    poses = tmp_path / "poses.csv"
    poses.write_text("pose_id\nP0\n")
    monkeypatch.chdir(tmp_path)
    args = ["templogger.py", "--trial", "walk", "--rx", "test", "--poses", "poses.csv",
            "--preflight", "0", "--tail", "0"]
    monkeypatch.setattr(sys, "argv", args + (["--mode", mode] if mode else []))
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    serial = Mock()
    monkeypatch.setattr(templogger.serial, "Serial", Mock(return_value=serial))
    monkeypatch.setattr(templogger, "reader", lambda *args: None)
    monkeypatch.setattr(templogger.time, "sleep", lambda sec: None)
    monkeypatch.setattr(templogger, "wait", lambda sec: None)
    monkeypatch.setattr(templogger, "wait_key", Mock(side_effect=KeyboardInterrupt if interrupt else None))

    def dispatch(command, check):
        serial.close.assert_called_once()
        trial = Path(command[2])
        meta = json.loads((trial / "meta.json").read_text())
        assert meta["completed"] and meta["config"]["poses"] == str(poses)
        assert command == [sys.executable, str(runner.ROOT / "implementation/run_inference.py"),
                           str(trial.resolve()), "--mode", mode]
        assert check

    child = Mock(side_effect=dispatch)
    monkeypatch.setattr(templogger.subprocess, "run", child)
    templogger.main()
    assert child.call_count == int(bool(mode) and not interrupt)
    meta, = (tmp_path / "trials").glob("*/meta.json")
    assert json.loads(meta.read_text())["completed"] == (not interrupt)


def test_partial_csi_truth_keeps_predictions_and_invalid_truth_fails(tmp_path, capsys):
    trial = tmp_path / "walk"
    raw_trial(trial)
    capture = runner.canonical_capture(trial)
    observations = capture / "observations.jsonl"
    rows = [json.loads(line) for line in observations.read_text().splitlines()]
    for row in rows:
        row["csi_magnitudes"] = [2] * 52
    observations.write_text("".join(json.dumps(row) + "\n" for row in rows))
    truth = capture / "truth.jsonl"
    label = dict(trial_id="demo", device_id="A", group_id="1")
    truth.write_text(json.dumps(label) + "\n")
    assert runner.main([str(trial), "--mode", "csi"]) == 0
    summary = Path(capsys.readouterr().out.splitlines()[-1])
    assert "Missing ground truth for assessed devices: B" in summary.read_text()
    assert (summary.parent / "epoch_1/csi/groups.json").is_file()
    assert (summary.parent / "truth.jsonl").read_bytes() == truth.read_bytes()
    for bad_label, message in [(label, "duplicate label"),
                               (dict(label, trial_id="other", device_id="B"), "expected trial")]:
        truth.write_text(json.dumps(label) + "\n" + json.dumps(bad_label) + "\n")
        assert runner.main([str(trial), "--mode", "csi"]) != 0
        assert message in capsys.readouterr().err
    assert list((trial / "results").glob("*/summary.md")) == [summary]


def test_wrong_channel_and_no_stops_fail_without_summary(tmp_path, capsys):
    trial = tmp_path / "walk"
    raw_trial(trial)
    rx = trial / "raw_RX1.log"
    rx.write_text(rx.read_text().replace(",6,", ",1,"))
    assert runner.main([str(trial), "--mode", "fusion"]) != 0
    err = capsys.readouterr().err
    assert "infer-csi" in err and str(trial / "results") in err
    (trial / "canonical/poses.jsonl").write_text("")
    assert runner.main([str(trial), "--mode", "rssi"]) != 0
    assert "no assignable stops" in capsys.readouterr().err
    assert not list((trial / "results").glob("*/summary.md"))


def test_clock_reset_skips_only_epoch_without_stops(tmp_path, capsys):
    trial = tmp_path / "walk"
    raw_trial(trial)
    capture = runner.canonical_capture(trial)
    observations = capture / "observations.jsonl"
    rows = [json.loads(line) for line in observations.read_text().splitlines()]
    prefix = dict(rows[0], pose_id=None, device_time_ms=9000, sample_index=0)
    for row in rows:
        row["sample_index"] += 1
    observations.write_text("".join(json.dumps(row) + "\n" for row in [prefix, *rows]))
    assert runner.main([str(trial), "--mode", "rssi"]) == 0
    summary = Path(capsys.readouterr().out.splitlines()[-1])
    assert "epoch_1/SKIPPED.txt" in summary.read_text()
    assert (summary.parent / "epoch_2/rssi/groups.json").is_file()
