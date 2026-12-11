# ECE 9500 Publication UML Standard (v2)

This is the canonical diagram design guide. The shared visual defaults and named color aliases live in `ece9500-theme.iuml`. Visual identity is mandatory; semantic categorization and layout are flexible. Prioritize technical accuracy and readability over rigid categorization.

## Source and rendering

- Write editable PlantUML `.puml` files, including conceptual graph illustrations when formal UML is not the best fit.
- Place `!include ece9500-theme.iuml` immediately after `@startuml` (adjust the relative path if necessary). Keep the shared theme unchanged unless intentionally revising the project-wide visual identity.
- Choose the diagram type based on the question: activity for processes, component for architecture, sequence for interactions, class for data models, and node-edge diagrams for graphs.
- Prefer top-to-bottom activity diagrams; choose other orientations or layout engines when they better communicate relationships. Use local spacing overrides when necessary, not a replacement visual theme.
- Store the `.puml` source and the shared `.iuml` file in version control. Use PNG as the default rendered format for reports and Google Slides. Export SVG when a publication or vector editor requires it. Use a consistent PlantUML version and installed fonts across renders.

## Canonical palette

| Alias | Hex | Preferred meaning |
|---|---|---|
| `ECE_BLUE` | `#ECF3FE` | Data sources, inputs, primary entities |
| `ECE_GREEN` | `#EFF9F3` | Preprocessing, validation, transformations, feature representations |
| `ECE_LAVENDER` | `#F0EDFC` | Algorithms, computational logic, inference |
| `ECE_CREAM` | `#FDF5E8` | Results, outputs, evaluation |
| `ECE_ROSE` | `#FCE8E8` | Errors, exceptions, exclusions, failed conditions |
| `ECE_TEAL` | `#E4F4F5` | Supporting systems, auxiliary information, configuration, metadata |
| `ECE_NEUTRAL` | `#F1F5F9` | General-purpose fallback; structural containers without a natural category |
| `ECE_WHITE` | `#FFFFFF` | Required activity action and decision fills, neutral backgrounds |

These aliases expand to PlantUML hex colors. For example, `partition ECE_BLUE "01  DATA SOURCES" { ... }` or `rectangle "Device A" as A ECE_BLUE`. Prefer the aliases over repeating literal fill colors so a palette change remains centralized.

### Color assignment strategies

1. **Semantic:** for workflows and process diagrams, use the preferred functional roles in the palette. Do not introduce a stage solely to use a color.
2. **Categorical:** for graphs, architectures and entity relationships, use color to differentiate entity types or logical groups. Default semantic meanings need not apply when they would obscure the intended distinction. Prefer existing compatible associations (e.g., blue device nodes and green feature-state nodes).
3. **Neutral with selective emphasis:** for conceptual, mathematical or algorithm illustrations without meaningful categories, use white or neutral slate as the dominant fill and apply pastel highlights only where they help communicate the central idea.

### Fallback and decision rules

- First identify the distinction the reader needs to understand. Choose the strategy that communicates it most clearly.
- Use the default semantic color if the element naturally fits the role and the mapping helps the reader. If not, use neutral slate or white.
- When multiple distinct types need separation, reuse colors from the canonical palette consistently; label categories or add a concise legend if their meaning is not self-evident.
- If the palette is insufficient, introduce additional complementary muted pastels only when needed; document their meanings. Do not introduce colors for decoration.
- Prefer two to four meaningful accent colors, but do not force a minimum or maximum when the content warrants otherwise.
- Treat rose as an exception/warning color by default. Do not use it for ordinary entities if an unused neutral alternative will suffice.
- Elements with the same semantic role or categorical type should share a color within a diagram. Preserve recurring category mappings across related diagrams whenever useful.
- Use solid white (`ECE_WHITE`) for all activity action boxes and decision diamonds, including exception paths and diagrams without partitions. Use pastel partition fills to distinguish stages. In other diagram types, apply pastel colors to nodes when they convey meaning.
- Ensure the diagram remains interpretable without color: label entities and distinguish relationships structurally.

## Visual and content rules

- White canvas; no shadows, gradients, or decorative clutter. Arial typography; dark slate text (`#334155`), subtle borders (`#CBD5E1`), thin slate arrows (`#64748B`). Titles are bold and centered; a smaller subtitle or project/report context is optional.
- Use rounded white activity action boxes, white decision diamonds, and subtle slate borders. Use numbered uppercase partition labels for ordered stages and simple node shapes appropriate to other diagram types.
- Prefer one action per activity node, verb-led labels and explicit line breaks when useful. Keep graph labels concise and identify state/feature encodings.
- Use `start` and `stop` for complete activity flows; label decision branches and use forks only for true concurrency. Use undirected graph edges for undirected associations rather than arrows implying control flow.
- Minimize crossing edges and clipped or excessively long labels; local geometry overrides are allowed to improve legibility. Preserve semantic and visual consistency even when diagram geometry differs.
- Add a bottom legend or note for essential assumptions, color mappings, synthetic examples or limitations, not redundant explanations.
- Verify diagrams against actual implementation or the supplied specification. Do not invent modules, algorithm steps, thresholds, results or paths. For this research project, distinguish independent evaluation ground truth from inference inputs; avoid implying that owner labels enter inference unless the actual implementation explicitly does so.
- Render and inspect each diagram for syntax errors, readability, topology, clipping and layout. Different PlantUML versions, engines and fonts may affect exact geometry.

## Reference designs

| Source | Purpose |
|---|---|
| `rssi-colocation-pipeline.puml` | Historical Report 1 activity diagram; four numbered pastel partitions and white actions. A style reference, not evidence of the final implementation. |
| `pearson-scoring.puml` | Focused RSSI Pearson baseline workflow based on the supplied Codex transcript. Includes invalid-pair handling and mutual-best positive matching. |
| `csi-state-graph.puml` | Synthetic bipartite graph with blue device nodes and green CSI state nodes; undirected associations. |

Use the most relevant reference as a design pattern, not as a mandatory template. Technical details in the examples must be rechecked against current code for new documentation.

## Rendering

From the repository root, validate and render the presentation diagrams in `docs/uml-output/`:

```bash
plantuml -checkonly docs/uml-output/*.puml
plantuml -tpng -Sdpi=192 docs/uml-output/*.puml
```

Render locally where possible. For Google Slides, copy the rendered image or use **Insert → Image → Upload from computer**. Keep the PNG at or above its intended display size in pixels so small labels stay sharp. [Google Slides image instructions](https://support.google.com/docs/answer/97447?hl=en)
