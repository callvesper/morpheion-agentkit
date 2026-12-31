# morpheion-agentkit

[简体中文](README.md) · **English**　|　`0.0.1` · Blender 4.5

Build 3D models locally from cross sections or parametric functions, then check the evaluated meshes and assemblies in Blender. The command line, Blender sidebar, Codex plugin and DSH Web preset share the same modeling tools.

![Three included examples, left to right: a teal knob, a cuff with two sliding rings and a violet pendant](docs/showcase.png)

## JSON keys

Use ASCII keys in all new recipes and reports. The [knob example](studio/samples/knob.json) uses `cross_sections`, `ring_points`, `segments` and `capped`. Text values, including object names, keep their original language. Current source reads legacy Chinese keys and rejects duplicate aliases. The [field map](studio/morpheion_core/json_io.py) lists the external names. Unmapped dynamic keys use a reversible `__utf8_` prefix and hexadecimal UTF-8 bytes.

**Blender compatibility** — Release 4.5-0.0.1 predates these keys. For ASCII recipes, build the [add-ons from main](https://github.com/callvesper/morpheion-blender-addon#readme) with `python3 -B build.py`. The [legacy knob recipe](https://github.com/callvesper/morpheion-blender-addon/blob/4.5-0.0.1/tests/fixtures/knob.json) works with the published ZIP.

## Blender add-ons

The CLI works independently. Both optional sidebar add-ons are developed, built and released separately in [morpheion-blender-addon](https://github.com/callvesper/morpheion-blender-addon) under GPL-3.0-or-later. Neither this repository nor its distributions include the Blender add-ons.

[Release 4.5-0.0.1](https://github.com/callvesper/morpheion-blender-addon/releases/tag/4.5-0.0.1) · [Main modeling add-on ZIP](https://github.com/callvesper/morpheion-blender-addon/releases/download/4.5-0.0.1/morpheion-blender-4.5-0.0.1.zip) · [Figure guide ZIP](https://github.com/callvesper/morpheion-blender-addon/releases/download/4.5-0.0.1/figure-guide-4.5-0.0.1.zip)

The first number identifies Blender and the second identifies the add-on. In Blender 4.5, open **Edit → Preferences → Add-ons → Install from Disk**, select the desired ZIP without extracting it and enable the add-on. Press N in the 3D Viewport to open the sidebar.

`./studio/cli plugins` prints download and integration instructions. For sidebar integration tests, set `MORPHEION_AGENTKIT_ADDON` to the absolute path of the main add-on ZIP above and run `./studio/cli verify init`. If a worker is running, first use `./studio/cli stop` so the next worker inherits the setting. Project exports that replay sidebar actions also require this ZIP.

## Three examples you can run

| Example and source | What to try | Measured in Blender 4.5.16 |
|---|---|---|
| [Knob](studio/samples/knob.json) | Shape the foot, neck and rounded cap with 15 cross sections. | The 34 mm loft evaluated to 5,472 triangles, with no boundary edges or self-intersection pairs. |
| [Cuff with two sliding rings](studio/samples/bracelet.cpp) | Increase the horizontal radius from 22 to 24 mm. The ring anchors follow the cuff. | The cuff widened from 44 to 48 mm. All three part pairs were checked in both versions, with no intersections detected. |
| [Violet pendant](studio/samples/pendant.cpp) | Increase the petal height from 13 to 15 mm and watch the connector move. | The petal control mesh grew from 14.55 to 16.55 mm tall. Neither version showed intersections between parts. |

The image shows default parameters, with display materials, studio lighting and a separate scale for each object. These static checks do not cover collisions during movement.

## Quick start

Use Python 3.11 or later, NumPy and Blender 4.5. Put Blender on your PATH or set `BLENDER` to its executable. The CLI prefers Blender’s bundled Python. Set `MORPHEION_AGENTKIT_PYTHON` to choose another interpreter with NumPy.

Run these commands from the repository root. On Windows, use `studio\cli.cmd`. The [Windows guide](studio/windows.md) is in Chinese.

```bash
./studio/cli --version
./studio/cli help
./studio/cli plan loft
./studio/cli loft studio/samples/knob.json --validate
./studio/cli loft studio/samples/knob.json --sample
./studio/cli stop
```

`--validate` returns measurements. `--sample` saves and reopens a standalone Blender file. Look for its path under `样件` in the JSON response. The CLI currently uses Chinese labels. Run `stop` when finished to shut down the background worker.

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

Under `部件` (parts), compare `控制网格尺寸mm` (control mesh dimensions in mm). Under `组装` (assembly), check `交叉对数` (intersecting pairs). Replace `--validate` with `--sample` to inspect the result in Blender.

</details>

## Character study · Zilian, the Violet Lotus

![Full view of Zilian with long hair, layered sleeves and a trailing skirt](docs/zilian-full.png)

[View the full-resolution portrait (2400 × 2880)](docs/zilian-portrait.png)

The full-length and upper-body views use the same pose. The wings, halo and backdrop are hidden so the hair, sleeves and skirt read clearly against the page. The four upper-body views below use the same orthographic scale. Click any view to inspect it at full resolution.

| Front · 0° | Three-quarter · 36° |
|:---:|:---:|
| [![Front view of the crown and neckline](docs/zilian-front.png)](docs/zilian-front.png) | [![Three-quarter view of the hair and shoulder](docs/zilian-angle.png)](docs/zilian-angle.png) |

| Profile · 90° | Back · 180° |
|:---:|:---:|
| [![Profile showing the face and hair volume](docs/zilian-side.png)](docs/zilian-side.png) | [![Back view of the layered hair](docs/zilian-back.png)](docs/zilian-back.png) |

Use the front view to check the alignment of the crown and neckline. Turn to the three-quarter and profile views to see where the hair overlaps the cheek. The back view shows how the locks separate. Only the renders are included. The character model, rig, textures and training data remain outside this repository.

## Installation and builds

- The [modeling manual](studio/README.md) and [tool roadmap](studio/roadmap.md) describe commands, dependencies and test coverage in Chinese.
- Run `python3 -B studio/release.py` to build the standalone toolkit at `studio/release/morpheion-agentkit-0.0.1.zip`.
- The [local Codex plugin](codex-morpheion-agentkit/README.md) and [DSH Web preset](dsh-morpheion-agentkit/README.md) require Node.js 22+ and npm. Run `python3 -B codex-morpheion-agentkit/build.py` to build both packages.
- The [modeling skill](.agents/skills/morpheion-agentkit-modeling/SKILL.md) guides diagnosis and verification. The tools run with your local user permissions. Use only trusted projects and inputs.

## License

The project's code, documentation and generic examples use [MITNC-1.0](LICENSE), which includes restrictions on use and redistribution by certain parties. The toolkit license excludes Zilian's character design and renders. Third-party components retain their own licenses.
