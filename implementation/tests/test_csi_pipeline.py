"""Report 2 acceptance fixtures. Trials use integer magnitudes in firmware order."""

import json
import random
from dataclasses import replace
from math import isnan
from pathlib import Path
from types import SimpleNamespace

import pytest

from colocation import csi, csi_commands, windows
from colocation.cli import main
from colocation.csi_commands import plot_device_graph
from colocation.models import Observation
from colocation.storage import read_json, write_json, write_observations

CONFIG = Path(__file__).resolve().parents[1] / "config/report2_csi.json"
PROFILE = CONFIG.with_name("csi_profile.example.json")


def recording(seed=None, ambiguous=False):
    rng = random.Random(seed)
    rows = []
    for w in range(3):
        for packet in range(4):
            for device in "ABCD":
                levels = [1, 2, 4, 1] if device in "AB" or ambiguous else [4, 2, 1, 1]
                if seed is not None:
                    levels = levels[w:] + levels[:w]
                gain = (2 if device in "BD" else 1) if seed is None else rng.randint(10, 30)
                amps = [
                    v * gain + (rng.randint(-1, 1) if seed is not None else 0)
                    for v in levels
                    for _ in range(13)
                ]
                rows.append(
                    Observation(
                        trial_id="demo",
                        device_id=device,
                        receiver_id="RX1",
                        sample_index=len(rows),
                        device_time_ms=w * 1000 + packet * 10,
                        channel=6,
                        rssi_dbm=-60,
                        csi_magnitudes=amps,
                    )
                )
    return rows


@pytest.mark.parametrize("seed", [None, 9500])
def test_capture_to_graph_and_direct_with_independent_truth(tmp_path, seed):
    inp = tmp_path / "observations.jsonl"
    wm = tmp_path / "windows.json"
    out = tmp_path / "result"
    rows = recording(seed)
    write_observations(inp, rows)
    if seed is None:
        poses = tmp_path / "poses.jsonl"
        poses.write_text(
            "\n".join(
                json.dumps(
                    dict(
                        trial_id="demo",
                        pose_index=i,
                        pose_id=str(i),
                        capture_start_ms=i * 1000,
                        capture_end_ms=i * 1000 + 30,
                    )
                )
                for i in range(3)
            )
        )
        mode = ["--poses", poses]
    else:
        mode = ["--time-ms", "1000"]
    assert main(list(map(str, ["prepare-windows", "--input", inp, *mode, "--out", wm]))) == 0
    assert (
        main(
            list(
                map(
                    str,
                    [
                        "infer-csi",
                        "--input",
                        inp,
                        "--window-map",
                        wm,
                        "--config",
                        CONFIG,
                        "--profile",
                        PROFILE,
                        "--out",
                        out,
                    ],
                )
            )
        )
        == 0
    )
    methods = read_json(out / "groups.json")["methods"]
    assert (out / "device_similarity_graph.png").read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    assert (out / "csi_band_fingerprints.png").read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    for name, m in methods.items():
        assert m["groups"] == [["A", "B"], ["C", "D"]]
        assert (out / f"{name}_similarity.png").stat().st_size > 0
    if seed is None:
        feat = read_json(out / "features.json")[0]
        assert (
            feat["bands"] == [0.5, 1, 2, 0.5] and feat["state"] == [0, 1, 2, 0] and feat["packet_count"] == 3
        )
        ac = next(p for p in methods["direct"]["pair_evidence"] if p["devices"] == ["A", "C"])
        assert ac["scores"] == pytest.approx([1 / 1.75] * 2)
        assert read_json(out / "summary.json")["excluded_by_window"] == 12
    truth = tmp_path / "truth.jsonl"
    truth.write_text(
        "\n".join(json.dumps(dict(trial_id="demo", device_id=d, group_id=g)) for d, g in zip("ABCD", "1122"))
    )
    metrics = tmp_path / "metrics.json"
    assert (
        main(
            list(
                map(
                    str,
                    [
                        "evaluate-csi",
                        "--predictions",
                        out / "groups.json",
                        "--truth",
                        truth,
                        "--out",
                        metrics,
                    ],
                )
            )
        )
        == 0
    )
    assert read_json(metrics)["methods"]["direct"]["metrics"]["pairwise_f1"] == 1


def test_band_fingerprints_follow_capture_order_and_leave_gaps(tmp_path, monkeypatch):
    features = [
        dict(device="A", window="10", bands=[1.2, 1.3, 1.4, 1.5]),
        dict(device="A", window="2", bands=[0.8, 0.9, 1.0, 1.1]),
    ]
    mapping = {"window_type": "pose", "intervals": {"0": [200, 250], "10": [300, 350], "2": [100, 150]}}
    save = csi_commands._save

    def check_figure(fig, path):
        assert len(fig.axes) == 4
        assert [tick.get_text() for tick in fig.axes[-1].get_xticklabels()] == ["2", "0", "10"]
        for index, ax in enumerate(fig.axes):
            first, missing, last = ax.lines[0].get_ydata()
            assert (first, last) == (features[1]["bands"][index], features[0]["bands"][index])
            assert isnan(missing)
            assert ax.get_shared_y_axes().joined(ax, fig.axes[0])
        save(fig, path)

    monkeypatch.setattr(csi_commands, "_save", check_figure)
    output = tmp_path / "csi_band_fingerprints.png"
    csi_commands.plot_band_fingerprints(features, mapping, output)
    assert output.is_file()


def test_missing_and_tied_evidence(tmp_path):

    rows = [replace(r, pose_id=str(r.device_time_ms // 1000)) for r in recording(ambiguous=True)]
    rows = [replace(r, csi_magnitudes=None) if r.device_id == "B" and r.pose_id == "2" else r for r in rows]
    m = dict(intervals=["0", "1", "2"], trial_id="demo", receiver_id="RX1", window_type="pose")
    cov, _, methods = csi.infer(rows, list("ABCDE"), m, read_json(CONFIG), read_json(PROFILE), {})
    b = next(cell for cell in cov if cell["device"] == "B" and cell["window"] == "2")
    assert b["rssi_packets"] == 4 and b["csi_packets"] == 0
    for result in methods.values():
        assert result["abstentions"] == ["B", "E"]
        assert result["status"]["A"] == "ambiguous"
        assert result["nominations"]["A"] is None
        assert all(pair["decision"] == "unknown" for pair in result["pair_evidence"])
    graph_path = tmp_path / "device_similarity_graph.png"
    plot_device_graph(methods["rwr"], list("ABCDE"), graph_path)
    assert graph_path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")


def test_invalid_shape_counts_and_exact_thresholds():

    row = replace(recording()[0], pose_id="p")
    vectors = ([3] * 13 + [5] * 13 + [4] * 26, [0] * 52, [2] * 51, [256] * 52, None)
    rows = [replace(row, sample_index=i, csi_magnitudes=v) for i, v in enumerate(vectors)]
    errors = {}
    coverage, features = csi.extract(rows, ["A"], ["p"], dict(min_packets=1, thresholds=[0.75, 1.25]), errors)
    assert features[0]["state"] == [1, 2, 1, 1]
    assert coverage[0]["invalid_csi"] == 3 and coverage[0]["missing_csi"] == 1


def test_mismatched_recording_and_reset_are_rejected(tmp_path):
    source = tmp_path / "observations.jsonl"
    path = tmp_path / "windows.json"
    rows = recording()
    write_observations(source, rows)
    windows.prepare(SimpleNamespace(input=source, out=path, poses=None, time_ms=1000))
    write_observations(source, rows[:-1])
    with pytest.raises(ValueError, match="does not match"):
        windows.mapped(rows[:-1], source, path)
    with pytest.raises(ValueError, match="clock epochs"):
        windows.check_recording([replace(r, device_time_ms=0) if r is rows[-1] else r for r in rows])
    windows.check_recording(list(reversed(rows)))


def test_row_order_and_device_names_do_not_resolve_a_tie():

    rows = recording(ambiguous=True)
    rename = dict(zip("ABCD", ["x", "a", "z", "f"]))
    rows = [
        replace(r, pose_id=str(r.device_time_ms // 1000), device_id=rename[r.device_id])
        for r in reversed(rows)
    ]
    _, _, methods = csi.infer(
        rows,
        sorted(rename.values()),
        dict(trial_id="demo", receiver_id="RX1", window_type="pose", intervals=["0", "1", "2"]),
        read_json(CONFIG),
        read_json(PROFILE),
        {},
    )
    for m in methods.values():
        assert set(m["status"].values()) == {"ambiguous"}
        assert all(len(partners) == 3 for partners in m["tied_candidates"].values())


def test_invalid_magnitudes_keep_rssi_and_line_provenance(tmp_path):
    from colocation.storage import load_observations

    inp = tmp_path / "observations.jsonl"
    write_observations(inp, recording()[:2])
    inp.write_text(inp.read_text().replace('"csi_magnitudes": [', '"csi_magnitudes": ["bad",', 1))
    errors = {}
    obs = load_observations(inp, csi_errors=errors)
    assert obs[0].rssi_dbm == -60 and obs[0].csi_magnitudes is None
    assert errors[0]["line"] == 1 and len(obs) == 2
