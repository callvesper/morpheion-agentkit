# morpheion-agentkit

[简体中文](README.md) · **English**　|　`0.0.1` · Blender 4.5

**morpheion-agentkit gives AI agents tools to describe, edit and verify complex 3D shapes in Blender.**

An artist can ask for a fuller silhouette or a softer transition between surfaces. To make that change on a body, face or garment, an agent has to decide where the edit should end, how far the surface should move and which features must stay intact. Listing thousands of vertex coordinates consumes context and says little about how those vertices should move together.

With morpheion-agentkit, the agent can express a shape through **functions, cross sections and constraints**. Geometry algorithms calculate the vertex movements. The agent can then compare variants using measurements from Blender’s evaluated mesh and renders from matching viewpoints. The artist can review the evidence, choose a variant or keep the original.

[Quick start](#quick-start) · [Examples](#examples) · [Integrations](#integrations) · [Modeling manual](studio/README.md) · [Roadmap](#roadmap)

## What problems does it solve?

| Modeling challenge | What the agent can do |
|---|---|
| A single render hides depth | Compare multiple views, cross sections and dimensions to distinguish silhouette changes from changes in depth. |
| Organic surfaces are expensive to specify vertex by vertex | Define a surface with a function or guide a region with a few sections, anchors and falloff distances. |
| A local edit can distort neighboring features | Protect selected regions and compare displacement, surface angles and cross sections before and after editing. |
| A mesh looks fine at rest but collapses or clips in motion | Inspect the deformed mesh at selected poses and times to locate intersections, lost contact and changes in shape. |
| Several rounds of edits make it hard to tell what helped | Save recipes and reports, repeat the same checks on each variant and track unresolved issues. |

## Design principles

**Describe shape with adjustable rules.** Build a surface from a parametric function or loft it through a sequence of cross sections. On an existing mesh, specify a target outline, local anchors and a transition region to control how neighboring vertices move.

**Use measurements to guide the next decision.** Break the design goal into questions that can be tested. For each edit, compare the change in the target region with its effect on nearby structures. Keep the measurements and the visual assessment separate so a reviewer can revisit both.

## Core capabilities

| Area | Tools and guides |
|---|---|
| Parametric modeling | Build forms from [JSON cross sections](studio/samples/knob.json) or [C++ functions](studio/samples/bracelet.cpp), vary parameters and check the assembly. |
| Organic surfaces | [Reshape sections on the existing mesh](studio/surface.md) and [compare local edits](studio/local_fit.md) at different strengths. |
| Anatomy and proportions | [Measure body proportions](studio/body.md) and compare the torso, limbs and joints with [anatomical references](studio/figure/README.md). |
| Facial details | Inspect [lower-face profiles and lip contours](studio/figure/README.md#下半脸) and [review individual sculpting strokes](studio/refine.md). |
| Clothing, hair and accessories | Work with [garment panels](studio/cloth.md), [layers of hair](studio/groom.md) and [accessory assemblies](studio/ornaments.md). |
| Topology and rigging | Inspect [edge flow](studio/topology.md), [rigs and weights](studio/rig.md) and [joint cross sections](studio/sections.md) across poses. |
| Motion checks | Locate [intersections and lost contact](studio/contact.md) and [check protected regions](studio/protect.md). |
| Visual review | Compare silhouettes, occlusion and overall form with [multi-view previews](studio/quickview.md). |

## How it works

The agent interprets the goal, selects tools and compares alternatives. The toolkit runs geometry operations, asks Blender to evaluate the result and returns evidence for review.

```mermaid
flowchart TD
    A[Design goal and model inputs] --> B[Agent plans the work]
    B --> C[Measure or try an edit]
    C --> D[Evaluate in Blender]
    D --> E[Geometry reports and multiple views]
    E --> F{Check the goal and constraints}
    F -->|Needs adjustment| B
    F -->|Accepted| G[Save the editable project and review notes]
    F -->|No benefit or insufficient evidence| H[Keep the original]
```

Start with `plan` to find an initial check. If you already have measurements, use `plan --report` to [choose the next tool](studio/diagnosis.md). Commands that support `--next` can return a recommendation alongside the measurements. Recommendations do not run automatically.

A single cold open can check dimensions, topology and external dependencies. [Plan the checks](studio/intent_plan.md) and [review the evidence](studio/task_evidence.md) for each one separately. You can [inspect or compare saved reports](studio/report_view.md) without running Blender again, and [audit sessions](studio/audit.md) for repeated calls, worker reuse and wait times.

## Examples

### Rigged knee · Deformation across poses

As the knee bends, the front needs to retain its rounded profile and volume while the back folds as the thigh and calf come together. An edit that works in one pose can distort another.

[![Side views of a rigged knee at 90°, 103°, 120° and 135° of flexion](docs/knee-flexion.jpg)](docs/knee-flexion.jpg)

Follow the outer curve from thigh to shin, then compare how the crease behind the knee lengthens from 90° to 135°. These are four poses of the rig. Determining whether the surfaces intersect requires inspecting the deformed mesh.

The toolkit can align [joint sections](studio/sections.md) at a common scale, inspect the front contour and [the fold behind the knee](studio/overlap.md) separately, and compare the original skinning with a corrective deformation. Run `./studio/cli plan knee` for the inspection workflow or `./studio/cli plan joint-cases knee-arc` for common pitfalls. Both commands return guidance. The pictured rig is not included.

### Test character · Multi-view review

![Full view of the test character with long hair, layered sleeves and a trailing skirt](docs/character-full.png)

[View the full-resolution portrait (2400 × 2880)](docs/character-portrait.png)

The full-length and upper-body views use the same pose. The wings, halo and backdrop are hidden so the hair, sleeves and skirt read clearly against the page. The four upper-body views below use the same orthographic scale. Click any view to inspect it at full resolution.

| Front · 0° | Three-quarter · 36° |
|:---:|:---:|
| [![Front view of the crown and neckline](docs/character-front.png)](docs/character-front.png) | [![Three-quarter view of the hair and shoulder](docs/character-angle.png)](docs/character-angle.png) |

| Profile · 90° | Back · 180° |
|:---:|:---:|
| [![Profile showing the face and hair volume](docs/character-side.png)](docs/character-side.png) | [![Back view of the layered hair](docs/character-back.png)](docs/character-back.png) |

Use the front view to check the alignment of the crown and neckline. Turn to the three-quarter and profile views to see where the hair overlaps the cheek. The back view shows how the locks separate. Only the renders are included. The character model, rig, textures and training data remain outside this repository.

### Muse · Four iterations in about six minutes

Using CPU rendering on a four-core VM, Muse went from a first head shape to a static bust with pointed ears, a laurel crown and a lily. The first head was nearly twice as tall as it was wide. Muse adjusted the cross sections from 247 × 126 mm to 207 × 138 mm (height × width), shortened the ears, raised the fringe and moved the lily outward to reveal the petals.

| Front | Three-quarter | Profile |
|:---:|:---:|:---:|
| [![Muse from the front](docs/muse-front.png)](docs/muse-front.png) | [![Muse at an angle](docs/muse-angle.png)](docs/muse-angle.png) | [![Muse in profile](docs/muse-side.png)](docs/muse-side.png) |

When the container blocked C++ compilation, Muse used `loft` to shape the head, neck, shoulders, hair and ears. After checking the parts with `export --verify`, Muse wrote a Blender Python script to build the facial features and ornaments, assign materials and assemble the bust. The saved scene contains **48 meshes and 98,240 triangles**.

The six-minute estimate covers four modeling iterations in Muse’s log. It excludes installation, practice with the sample and final verification. We generated the views above later from the delivered scene using [CPU previews](studio/fast_preview.md). This static blockout has no mouth interior, facial rig or animation.

### Three parametric examples you can run

![Three included examples, left to right: a teal knob, a cuff with two sliding rings and a violet pendant](docs/showcase.png)

| Example and source | What to try | Measured in Blender 4.5.16 |
|---|---|---|
| [Knob](studio/samples/knob.json) | Shape the foot, neck and rounded cap with 15 cross sections. | The 34 mm loft evaluated to 5,472 triangles, with no boundary edges or self-intersection pairs. |
| [Cuff with two sliding rings](studio/samples/bracelet.cpp) | Increase the horizontal radius from 22 to 24 mm. The ring anchors follow the cuff. | The cuff widened from 44 to 48 mm. All three part pairs were checked in both versions, with no intersections detected. |
| [Violet pendant](studio/samples/pendant.cpp) | Increase the petal height from 13 to 15 mm and watch the connector move. | The petal control mesh grew from 14.55 to 16.55 mm tall. Neither version showed intersections between parts. |

The image shows default parameters, with display materials, studio lighting and a separate scale for each object. These static checks do not cover collisions during movement.

[Head fitting](studio/head_blank.md) uses the native generator and section measurements. Run `./studio/cli generate head --preset round --fit-view first.html` to set millimetre targets in an offline three-view report. Fit them with `--fit targets.json`. Add `--jaw-follow 1` to distribute changes under the chin and into the front of the neck.

[Character fitting](studio/character.md) takes explicit front and profile images. Run `./studio/cli generate character --style portrait --front face.png --output first`. Add `--body-front` and `--body-side` for a standing figure. Preview six expression keys in first/index.html and iterate with `--reuse first`. Hands and feet are simplified. The output has no body rig.

## Quick start

Use Python 3.11 or later, NumPy and Blender 4.5. Put Blender on your PATH or set `BLENDER` to its executable. The CLI prefers Blender’s bundled Python. Set `MORPHEION_AGENTKIT_PYTHON` to choose another interpreter with NumPy.

Build an editable knob without installing any Blender add-ons. Run these commands from the repository root with unused paths for `knob.blend` and `knob-checks.json`. On Windows, use `studio\cli.cmd`. The [Windows guide](studio/windows.md) is in Chinese.

```bash
./studio/cli plan loft
./studio/cli loft studio/samples/knob.json --validate --next
./studio/cli export studio/samples/knob.json knob.blend --verify
./studio/cli inspect --delivery --example > knob-checks.json
./studio/cli inspect --delivery knob.blend --spec knob-checks.json
./studio/cli stop
```

1. `plan loft` explains what to check when building a surface through a sequence of cross sections.
2. `--validate --next` returns measurements and a recommendation. Compare `model_triangles`, `evaluated_boundary_edges` and `self_intersections` under `model_parts.model_loft` with the table above.
3. [`export`](studio/standalone_export.md) saves an editable Blender project. Separate processes compare the mesh, UVs, embedded recipe and other data before and after saving. Check `verified` for export integrity.
4. [`inspect --delivery`](studio/delivery_check.md) checks the saved file against a specification. This example requires a height of 34 mm and a base diameter of 20 mm, plus topology and dependency checks. Read `passed` and `issues`. Adapt the spec for your own design.
5. `stop` shuts down the current environment’s loft worker. On Linux, the first evaluation starts Blender on demand. Subsequent commands can reuse it within the same runtime. Separate PID namespaces get independent workers. See [worker lifecycle](studio/INTEGRATION.md#后台生命周期).

Run `./studio/cli status --pretty` without starting Blender. Before the first probe, `probe_state: not_probed` includes a preliminary check of the mount used by bubblewrap’s `--disable-userns`. The first evaluation or `start` tests a C++ program inside the sandbox. If the container blocks it, build parts from JSON cross sections and assemble them in Blender.

For assemblies, run `./studio/cli inspect --delivery model.blend --list` to find mesh names. Use `./studio/cli inspect --delivery --example multi` to get a [sample specification](studio/delivery_check.md) for dimensions, geometry, surface clearance and contact between selected parts.

Run `./studio/cli plan --from-spec checks.json` to list checks for each object and pair. DSH and Codex can [reuse one cold-open report](studio/task_evidence.md) across those checks. If a shaft should sit inside its housing, declare that pair in the [assembly recipe](studio/standalone_export.md). Use [matched views](studio/fast_preview.md) to review the appearance of two versions separately from surface measurements.

### Start with a hair lock, an ornament or a material

Try editing the path in a single lock. Run these commands from the repository root using a new recipe filename.

```bash
./studio/cli example locks --pretty > locks.json
./studio/cli plan --recipe locks.json --stage refine
./studio/cli locks locks.json
./studio/cli export locks.json locks.blend --verify --iterate
```

Use `example ornaments` for a bead or `example material` for a material swatch. [Planning](studio/intent_plan.md) reads the recipe structure and suggests a command. Static export works without the sidebar. With `--iterate`, existing projects stay untouched and the receipt lists the new path, such as `locks-v002.blend`. See `help locks --verbose` for the full motion and project workflow.

### Preview three views on Linux without a GPU

With g++ installed, run `./studio/cli views --quick knob.blend --output knob-views` to inspect the exported model from the front, an oblique angle and the side. For a loft recipe, use `./studio/cli loft studio/samples/knob.json --quick`. Both paths use CPU rasterization and require neither CUDA nor EGL. The previews show geometry and approximate solid colors. For lighting and materials on a CPU-only machine, try `./studio/cli loft studio/samples/knob.json --render --device cpu --samples 4`. See [preview and Cycles options](studio/fast_preview.md) for details.

<details>
<summary>Compare the cuff and pendant variants on Linux</summary>

Function generation requires g++, bubblewrap, prlimit and libseccomp. Run only trusted C++ sources. The commands below leave the supplied examples unchanged.

```bash
./studio/cli generate studio/samples/bracelet.cpp --error 0.015 --validate
./studio/cli generate studio/samples/bracelet.cpp --params '{"horizontal_radius":24}' --error 0.015 --validate
./studio/cli generate studio/samples/pendant.cpp --error 0.015 --validate
./studio/cli generate studio/samples/pendant.cpp --params '{"petal_height":15}' --error 0.015 --validate
./studio/cli stop
```

Compare the part dimensions and intersection checks across variants. Replace `--validate` with `--sample` to inspect the model in Blender.

</details>

## Integrations

| Workflow | Entry point |
|---|---|
| Scripts and automation | [CLI manual](studio/README.md) · Run `./studio/cli help --index` from the repository root. |
| Local work with Codex | [Codex plugin](codex-morpheion-agentkit/README.md) · Search, plan, execute, diagnose, review and resume tasks over MCP. |
| Multi-session work in DSH Web | [DSH Web preset](dsh-morpheion-agentkit/README.md) · Track open items, measurements and review status by project. |
| Direct editing in Blender | [Standalone sidebar add-ons](https://github.com/callvesper/morpheion-blender-addon) · Adjust parameters and inspect the result interactively. |

<details>
<summary>Blender build and installation</summary>

Run `python3 -B build.py` on the main branch of the [add-on repository](https://github.com/callvesper/morpheion-blender-addon). Choose the ZIP you need in `downloads/` and install it from disk.

### Blender add-ons

The CLI works independently. Both optional sidebar add-ons are developed, built and released separately in [morpheion-blender-addon](https://github.com/callvesper/morpheion-blender-addon) under GPL-3.0-or-later. Neither this repository nor its distributions include the Blender add-ons.

The first number identifies Blender and the second identifies the add-on. In Blender 4.5, open **Edit → Preferences → Add-ons → Install from Disk**, select the desired ZIP without extracting it and enable the add-on. Press N in the 3D Viewport to open the sidebar.

`./studio/cli plugins` prints build and integration instructions. For sidebar integration tests, set `MORPHEION_AGENTKIT_ADDON` to the absolute path of the main add-on ZIP above and run `./studio/cli verify init`. If a worker is running, first use `./studio/cli stop` so the next worker inherits the setting. Project exports that replay sidebar actions also require this ZIP.

</details>

<details>
<summary>JSON recipes and compatibility with older files</summary>

Use ASCII keys in all new recipes and reports. The [knob example](studio/samples/knob.json) uses `cross_sections`, `ring_points`, `segments` and `capped`. Text values, including object names, keep their original language. Current source reads legacy Chinese keys and rejects duplicate aliases. The [field map](studio/morpheion_core/json_io.py) lists the external names. Dynamic names that need escaping appear as values in `"$named": [["帽子", 1]]`. Older `__utf8_` fields remain readable. Use `--pretty` for indentation. `report --level raw` preserves original report fields.

</details>

## Current limitations

- **Art direction.** Measurements can help compare variations. Style, expression and intentional exaggeration still require judgment against the design brief.
- **Automation.** The agent needs explicit model inputs, recipes or measurements. Local fitting requires a target region and protection constraints. Some comparisons require identical topology and vertex order.
- **Motion.** Checks cover the selected poses, sample times and parts. Collisions can still occur between samples.

## Roadmap

**GPT-6.3 Astra remains the only model the team has verified across the full agent modeling workflow.** Muse demonstrated lofting, per-part export and scripted assembly. Independent surface refinement and motion review still need testing with other models.

### 1. Make reliable modeling less dependent on the agent

Our goal is a comparable baseline of performance on common modeling tasks for models such as DeepSeek and Kimi. We plan to move more decisions into the toolkit, starting with identifying missing inputs, recommending the next check from measurements, blocking edits that violate protection constraints and recovering from failed operations.

We plan to compare models on the same tasks with identical inputs and tool-call budgets. Alongside completion rates, we will track unintended edits, missed defects, rework and human interventions. When evidence is insufficient, a reliable agent should be able to identify what is missing and leave the original intact.

### 2. Train auxiliary models for modeling and quality checks

- **Modeling assistance.** Combine 3D structure and multiple views to relate proportions, volume and surface transitions. Help the agent locate regions to adjust, estimate the extent of an edit and compare alternatives. Preserve stylistic variation without treating deviations from average proportions as defects.
- **Quality checks.** Combine geometry measurements with comparisons across poses to flag possible collapse, unintended creases, intersections and changes to neighboring regions. Identify the location, pose and evidence for each finding.

Auxiliary models will initially provide recommendations. We plan to compare the assisted workflow with the existing tools alone on held-out assets and real editing tasks, checking whether assistance reduces missed defects and rework without increasing unintended edits.

## Documentation and builds

- The [modeling manual](studio/README.md) and [tool roadmap](studio/roadmap.md) describe commands, dependencies and test coverage in Chinese.
- Run `python3 -B studio/release.py` to build the standalone toolkit at `studio/release/morpheion-agentkit-0.0.1.zip`.
- The [local Codex plugin](codex-morpheion-agentkit/README.md) and [DSH Web preset](dsh-morpheion-agentkit/README.md) require Node.js 22+ and npm. Run `python3 -B codex-morpheion-agentkit/build.py` to build both packages.
- The [modeling skill](.agents/skills/morpheion-agentkit-modeling/SKILL.md) guides diagnosis and verification. The tools run with your local user permissions. Use only trusted projects and inputs.

## License

The project's code, documentation and generic examples use [MITNC-1.0](LICENSE), which includes restrictions on use and redistribution by certain parties. The toolkit license excludes the knee comparison image and the test character design and renders. Third-party components retain their own licenses.
