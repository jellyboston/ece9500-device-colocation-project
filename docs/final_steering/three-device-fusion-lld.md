# Low-level design for opt-in three-device fusion

**Status** · Implemented as an opt-in experimental mode after design approval.

## Goal

Give fusion a way to report a three-device colocation group while preserving the results that the team already uses. The first version supports groups of up to three, requires evidence for every pair inside a trio, and keeps its predictions and evaluation separate from the pair-only baseline.

The current limit matters for the labeled RSSI trials. A true trio contains three true pairs. A partition limited to two-device groups can recover at most one of those three pairs. The experimental mode tests whether allowing a fully supported trio improves recovery on recordings that contain usable evidence from both signals. [Example labeled trial](../../final-evaluation/rssi_experiments_fixed_dec8/dec2t5_square_20261203-000234/rssi_20261208-031407-841035/truth.jsonl)

## Entry point and isolation

- Use `./run-inference CAPTURE --mode fusion-three --out RESULTS`. This mode is available in the offline runner. Capture and logger behavior stay on the existing path.
- Prepare one receiver-clock window map per epoch, and run the same two signal stages with the same settings as pair-only fusion. Reuse their normal exports in a fresh `fusion-three_<timestamp>/epoch_N/` directory.
- Pass the two exported graph decision tables to the experimental combiner. Write the result as `fusion_three.json` and label the run **Experimental three-device fusion** in `summary.md`. Preserve the upstream `rssi/` and `csi/` evidence beside it. Use the runner’s fresh output-directory behavior and publish the summary after the required exports succeed.
- The existing `--mode rssi`, `--mode csi`, and `--mode fusion` commands retain their inference and output paths. The low-level `fuse` command runs pair-only fusion, and `fuse-three` requires a fresh output file. Existing evaluation folders remain the record of earlier runs.
- Ground truth enters only in a separate evaluation step. A user can fall back to `--mode fusion` with the same capture at any time. [Current runner and fusion dispatch](../../implementation/run_csi.py#L123) · [Current input and output contracts](../../implementation/README.md#run-individual-stages)

## Input and validation

Consume the existing `methods.rwr.pair_evidence` from each signal export. Each row already carries directional scores, shared usable windows, and a coverage eligibility flag. RSSI computes those scores before its grouping rule. CSI exports directional scores for coverage-eligible pairs. The experimental combiner can use that evidence directly and leave RSSI and CSI feature extraction, graph construction, and score calculation intact. It computes its own nominations and pair decisions from the scores. [RSSI fusion export](../../implementation/colocation/fusion.py#L32) · [CSI score export](../../implementation/colocation/csi.py#L122)

Validate the two exports with the existing input contract before using their scores. Require matching trial, receiver, recording hash, window-map hash and mode, device mapping, and reference transmitter exclusions. Require complete device and pair tables and consistent per-signal shared-window IDs. Validate that directionally indexed scores are finite numbers or null. A coverage-eligible row with a null directional score stays unresolved as `missing_score`. An absent pair row, malformed score, or incompatible context fails the experimental stage with an input error. [Current fusion validation](../../implementation/colocation/fusion.py#L54)

## Experimental pair nominations

1. Within each signal, apply the existing device and shared-window coverage requirement using the exported eligibility flag. Rank only eligible pairs with scores in both directions. For each direction, a candidate score must be positive and meet the signal's existing minimum when configured. RSSI uses its configured minimum directional similarity. CSI uses positive RWwR scores.
2. Let each device nominate up to **two** partners based on descending directional score. Apply the existing tie tolerances, exact ties for RSSI and the configured tolerance for CSI. Treat a set of scores within tolerance of the highest remaining score as a block. Nominate a whole block when it fits in the remaining slots. If the block straddles the cutoff, withhold the whole block and stop filling slots. Thus two tied candidates can both be nominated if both fit. Device IDs give a stable display order.
3. Emit one decision per unordered pair per signal. Use **Yes** for mutual nominations, **Unknown** for insufficient coverage, a missing eligible score, or a pair involved in a cutoff tie, and **No** for the remaining assessed pairs. Record the reason and directional scores, ranks, and nominations. This mode applies the coverage gate before ranking for both signals. Pair-only RSSI fusion retains its current ranking and coverage order.
4. Apply the existing three-valued AND and OR rules to the new decisions. AND takes the more restrictive decision and OR the more permissive decision in the order `No < Unknown < Yes`. For example, `Yes + Unknown` gives `Unknown` for AND and `Yes` for OR. Preserve which signal supported each candidate link. [Existing decision table](../report2_steering/Report2_fusion_lld.md#pair-decisions)

## Final groups

For each rule independently, create an undirected graph from candidate **Yes** links. A connected set is a set of devices you can reach from one another by following those links. Apply the same grouping policy to the experimental single-signal predictions so the cap and evidence requirement are comparable across RSSI, CSI, AND, and OR.

| Candidate structure | Final result |
|---|---|
| Two connected devices | Report the pair. |
| Three connected devices with all three links | Report the trio. |
| Three connected devices with only two links | Mark all three ambiguous and withhold both links. |
| Four or more connected devices | Mark the whole set ambiguous and preserve its candidate links for inspection. |
| Device with no candidate link and at least one unresolved pair decision | Record an abstention with the underlying reason. |
| Device with assessed alternatives that all declined | Report it as an unmatched singleton. A one-device capture abstains with `no_peer`. |

A–B and A–C alone could be competing matches. Requiring B–C gives a concrete evidence rule for a trio. Oversized and incomplete sets are withheld as a whole, so the implementation does not pick a subset by device name or arbitrary traversal order. A separate valid pair or trio remains reportable. Preserve missing or tied evidence on the affected pair rows even when another signal provides enough OR support. Pair-only nominations cannot produce a triangle under either rule, so changing just the final size limit would never produce a supported trio. [Current pair nomination and conflict rules](../../implementation/colocation/grouping.py#L130) · [Current grouping](../../implementation/colocation/fusion.py#L105)

## Output and evaluation

- Keep the existing pair-row and method-result structure in the experimental file. Include the experimental policy version, group-size cap, nomination cap, tie policy, and coverage-first ranking rule in provenance. Write the recomputed signal evidence and its provenance beside the AND and OR decisions. Label the experimental RSSI and CSI results as **three-device single-signal comparisons**, distinct from the ordinary standalone outputs.
- Extend the existing evaluation path only where needed to identify the experimental protocol. The scorer already expands any clean group into its member pairs and checks that each final pair had candidate support. Evaluate or pool pair-only and three-device results in separate invocations or reports, and include the policy in the pooling compatibility check. Use one labeled evaluation epoch per trial for pooled reports under the existing unique-trial-ID contract. Report additional epochs separately.
- Run both policies on the same compatible captures, device rosters, window maps, and truth labels. Supply one independent group label per measured device, including singletons. Freeze the experimental policy before scoring labeled trials. For records without truth, show decision coverage, conflicts, and abstentions.
- Report final-group pairwise precision, recall, F1, pair counts, coverage, and abstentions. Include candidate counts and exact trio recovery so readers can distinguish an improvement in individual links from recovery of the whole group. Keep the full-trial view as the primary comparison. The optional common-evidence view helps explain cases with missing CSI. A saved RSSI-only evaluation does not supply the matching CSI evidence required for a fusion comparison. [Evaluator](../../implementation/colocation/fusion_evaluate.py#L53) · [Existing evaluation protocol](../report2_steering/Report2_fusion_lld.md#metrics-for-the-report)

## Regression checks before trusting the new mode

Capture baseline outputs **before making code changes**. Use a fresh results directory and record the revision, Python environment, configs and CSI profile, input capture and window-map hashes, and truth hashes where applicable. Use the existing seeded fusion fixture for a reproducible baseline and a real compatible capture when available. Keep the baseline and post-change replays separate from published evaluation files.

| Check | Required result |
|---|---|
| Standalone RSSI before and after | On identical ordered inputs and settings, groups and Pearson baseline groups, directional scores, usable coverage, and assessment or abstention diagnostics match. Compare evaluation metrics where labels are available. |
| Standalone CSI before and after | RWwR and direct groups, directional scores, ranks, coverage, ties, abstentions, and evaluation metrics where available match. Existing plot outputs still render through the normal command. |
| Default fusion before and after | Compare both signals' pair evidence, AND and OR candidate decisions, final groups, statuses, conflicts, abstentions, and decision counts. Existing evaluation output agrees on the same truth. |
| Supported trio | Complete support for A–B, A–C, and B–C produces one final trio and three supported final pairs. Cover an AND trio supported by both signals and an OR trio whose support is split across signals. |
| Competing or oversized matches | An open triangle is withheld in full. A connected set larger than three is withheld even if it contains a triangle. An unrelated supported group still passes. |
| Missing CSI | RSSI supports all three links. CSI supports two and has insufficient coverage for the third. AND withholds the open triangle and OR reports the trio. With an unresolved link in both signals, neither rule invents that link. |
| Ties and determinism | Ties that fit within two slots are retained. A cutoff tie is withheld. Reversing pair direction, swapping signal files, and shuffling rows preserves decisions and group membership. |
| Input validation and isolation | Reject mismatched window maps or recordings and incomplete evidence. Fresh output folders preserve prior runs. A runner test exercises the opt-in path and verifies that the existing modes still use their normal dispatch. |
| Labeled comparison | On the same compatible captures, report the experimental and pair-only side by side with per-trial changes in true pairs, false pairs, misses, and conflicts. Confirm that each final trio scores as three pairs and that an exact-trio count is shown separately. |

Compare structured results after excluding fields that only identify a new run, such as timestamps and output paths. On the same environment, require exact equality for discrete decisions and deterministic scores. Any discrepancy in an existing mode blocks approval of the experimental change until explained and resolved. Successful software checks establish behavior. A claim of improved accuracy requires compatible labeled trials.

## Approved experimental policy

The offline mode uses coverage-first ranking, two nominations per device, and a closed triangle for each trio. Keep reports for this policy separate from the pair-only baseline so the team can review the comparison.

## Implementation verification

The before-and-after replay matched all 162 artifacts after normalizing generated paths and timestamps. It covered five standalone RSSI runs, two standalone CSI runs, default fusion on both CSI captures, and the seeded fusion control with evaluation. The synthetic end-to-end trio test verified all three true pairs and one exact trio. The experimental L-shaped replay had no independent labels and was used to check report generation and conflict handling.
